"""Streaming text extraction with native source locators, never Office execution.

Office support is OOXML (.pptx/.docx/.xlsx), not legacy binary formats.
Images, charts and embedded objects are explicitly outside text coverage.
"""
from __future__ import annotations

import posixpath
import re
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

VERSION = "ooxml-poppler-v1"
SUPPORTED = {".pptx", ".docx", ".xlsx", ".pdf", ".txt", ".md"}
LEGACY = {".ppt", ".doc", ".xls"}
MAX_XML_BYTES = 256 * 1024 * 1024
MAX_UNIT_CHARS = 4 * 1024 * 1024
N = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


@dataclass
class Unit:
    locator: str
    text: str


def bounded_xml(z: zipfile.ZipFile, name: str):
    info = z.getinfo(name)
    if info.file_size > MAX_XML_BYTES:
        raise ValueError(f"XML part exceeds extraction limit: {name}")
    stream = z.open(name)
    # Reject DTDs/internal entities as well as external references.
    prefix = stream.read(4096)
    if b"<!DOCTYPE" in prefix or b"<!ENTITY" in prefix:
        stream.close()
        raise ValueError("DTD/entity declarations are not supported")
    stream.close()
    return z.open(name)


def xml(z, name):
    with bounded_xml(z, name) as f:
        return ET.parse(f).getroot()


def rels(z, part):
    rel_path = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if rel_path not in z.namelist():
        return {}
    result = {}
    for el in xml(z, rel_path):
        if el.get("TargetMode") == "External":
            continue
        target = el.get("Target", "")
        target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), target))
        if not target.startswith("../"):
            result[el.get("Id")] = (target, el.get("Type", ""))
    return result


def text(el, tag):
    return "".join(x.text or "" for x in el.iter(tag))


def docx(z):
    with bounded_xml(z, "word/document.xml") as f:
        count = 0
        for event, el in ET.iterparse(f, events=("end",)):
            if el.tag == f"{{{N['w']}}}p":
                count += 1
                value = text(el, f"{{{N['w']}}}t")
                if value.strip():
                    yield Unit(f"paragraph {count} (including table paragraphs)", value)
                el.clear()
        # DOCX page numbers depend on a renderer; never fabricate them.


def pptx(z):
    presentation = xml(z, "ppt/presentation.xml")
    links = rels(z, "ppt/presentation.xml")
    for number, slide_id in enumerate(presentation.findall("p:sldIdLst/p:sldId", N), 1):
        part = links[slide_id.get(f"{{{N['r']}}}id")][0]
        slide = xml(z, part)
        paragraphs = [text(p, f"{{{N['a']}}}t") for p in slide.findall(".//a:p", N)]
        yield Unit(f"slide {number}", "\n".join(paragraphs))
        for note_part, kind in rels(z, part).values():
            if kind.endswith("/notesSlide"):
                note = xml(z, note_part)
                # Exclude slide-number/header/footer placeholders from notes.
                values = []
                for shape in note.findall(".//p:sp", N):
                    ph = shape.find(".//p:ph", N)
                    if ph is not None and ph.get("type") in {"sldNum", "hdr", "ftr", "dt", "sldImg"}:
                        continue
                    values += [text(p, f"{{{N['a']}}}t") for p in shape.findall(".//a:p", N)]
                if any(v.strip() for v in values):
                    yield Unit(f"slide {number}, speaker notes", "\n".join(values))


def xlsx(z):
    # Disk-backed shared-string table: large workbooks need not put every string in RAM.
    with tempfile.TemporaryDirectory(prefix="sme-strings-") as td:
        db = sqlite3.connect(str(Path(td) / "strings.db"))
        try:
            db.execute("CREATE TABLE strings(id INTEGER PRIMARY KEY, value TEXT)")
            if "xl/sharedStrings.xml" in z.namelist():
                with bounded_xml(z, "xl/sharedStrings.xml") as f:
                    index = 0
                    for event, el in ET.iterparse(f, events=("end",)):
                        if el.tag == f"{{{N['s']}}}si":
                            db.execute("INSERT INTO strings VALUES (?,?)", (index, text(el, f"{{{N['s']}}}t")))
                            index += 1
                            el.clear()
                db.commit()
            workbook = xml(z, "xl/workbook.xml")
            links = rels(z, "xl/workbook.xml")
            for sheet in workbook.findall("s:sheets/s:sheet", N):
                part = links[sheet.get(f"{{{N['r']}}}id")][0]
                sheet_name = sheet.get("name", "Sheet")
                with bounded_xml(z, part) as f:
                    for event, el in ET.iterparse(f, events=("end",)):
                        if el.tag != f"{{{N['s']}}}row":
                            continue
                        cells = []
                        for cell in el.findall("s:c", N):
                            value = cell.findtext("s:v", default="", namespaces=N)
                            kind = cell.get("t")
                            if kind == "s" and value:
                                row = db.execute("SELECT value FROM strings WHERE id=?", (int(value),)).fetchone()
                                value = row[0] if row else "[missing shared string]"
                            elif kind == "inlineStr":
                                value = text(cell, f"{{{N['s']}}}t")
                            formula = cell.findtext("s:f", namespaces=N)
                            if formula is not None:
                                value = f"formula ={formula}; cached value={value or '[not available]'}"
                            if value:
                                cells.append(f"{cell.get('r', '?')}={value}")
                        if cells:
                            yield Unit(f"sheet {sheet_name!r}, row {el.get('r', '?')}", " | ".join(cells))
                        el.clear()
        finally:
            db.close()


def pdf(path):
    executable = shutil.which("pdftotext")
    if executable:
        with tempfile.TemporaryDirectory(prefix="sme-pdf-") as td:
            output = Path(td) / "text.txt"
            run = subprocess.run([executable, "-layout", str(path), str(output)], capture_output=True, timeout=300)
            if run.returncode:
                raise ValueError("PDF extraction failed: " + run.stderr.decode("utf-8", "replace")[:500])
            with output.open(encoding="utf-8", errors="replace") as f:
                page, carry = 1, ""
                while block := f.read(65536):
                    carry += block
                    while "\f" in carry:
                        value, carry = carry.split("\f", 1)
                        yield Unit(f"page {page}", value)
                        page += 1
                    if len(carry) > MAX_UNIT_CHARS:
                        raise ValueError("PDF page exceeds text limit")
                if carry.strip():
                    yield Unit(f"page {page}", carry)
    else:
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("PDF support needs Poppler pdftotext or pip install '.[pdf]'") from exc
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs require an unlocked source copy")
        for i, page in enumerate(reader.pages, 1):
            yield Unit(f"page {i}", page.extract_text() or "")


def units(path: Path):
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        with path.open(encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                if line.strip():
                    yield Unit(f"line {i}", line.rstrip())
    elif suffix == ".pdf":
        yield from pdf(path)
    elif suffix in {".docx", ".pptx", ".xlsx"}:
        with zipfile.ZipFile(path) as z:
            if sum(p.file_size for p in z.infolist()) > 2 * 1024**3:
                raise ValueError("Office package exceeds 2 GiB expanded-size limit")
            yield from {".docx": docx, ".pptx": pptx, ".xlsx": xlsx}[suffix](z)
    else:
        raise ValueError("Unsupported format; convert legacy Office files to OOXML first")


def chunks(unit: Unit, size=1800, overlap=200):
    if size < 200 or overlap < 0 or overlap >= size:
        raise ValueError("Require chunk size >=200 and 0 <= overlap < size")
    if len(unit.text) > MAX_UNIT_CHARS:
        raise ValueError(f"Text unit exceeds limit: {unit.locator}")
    value = unit.text.strip()
    start, part = 0, 1
    while start < len(value):
        end = min(start + size, len(value))
        if end < len(value):
            boundary = value.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        yield Unit(unit.locator + (f", text part {part}" if len(value) > size else ""), value[start:end])
        if end >= len(value):
            break
        start = max(start + 1, end - overlap)
        part += 1
