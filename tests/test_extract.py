import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from sme_context.extract import Unit, chunks, units
from sme_context.ingest import ingest
from sme_context.store import Store


def package(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in members.items():
            z.writestr(name, value)


def simple_pdf(path, message="Customer identifiers support a shared service"):
    stream = f"BT /F1 12 Tf 72 720 Td ({message}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(output)


class FormatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_word_table_paragraphs_and_locators(self):
        path = self.root / "sample.docx"
        package(path, {"word/document.xml": '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Customer Data Services</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Annual cost</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>£2.4 million</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'''})
        result = list(units(path))
        self.assertEqual([x.text for x in result], ["Customer Data Services", "Annual cost", "£2.4 million"])
        self.assertIn("paragraph 3", result[2].locator)

    def test_presentation_order_and_speaker_notes(self):
        path = self.root / "sample.pptx"
        package(path, {
            "ppt/presentation.xml": '''<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId r:id="r2"/><p:sldId r:id="r1"/></p:sldIdLst></p:presentation>''',
            "ppt/_rels/presentation.xml.rels": '''<Relationships><Relationship Id="r1" Target="slides/slide1.xml"/><Relationship Id="r2" Target="slides/slide2.xml"/></Relationships>''',
            "ppt/slides/slide1.xml": '''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Second displayed slide</a:t></a:r></a:p></p:sld>''',
            "ppt/slides/slide2.xml": '''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>First displayed slide</a:t></a:r></a:p></p:sld>''',
            "ppt/slides/_rels/slide2.xml.rels": '''<Relationships><Relationship Id="n1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide2.xml"/></Relationships>''',
            "ppt/notesSlides/notesSlide2.xml": '''<p:notes xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr><a:p><a:r><a:t>Speaker caveat: pilot unapproved</a:t></a:r></a:p></p:sp></p:notes>''',
        })
        result = list(units(path))
        self.assertEqual(result[0].text, "First displayed slide")
        self.assertEqual(result[0].locator, "slide 1")
        self.assertIn("pilot unapproved", result[1].text)
        self.assertEqual(result[1].locator, "slide 1, speaker notes")
        self.assertEqual(result[2].text, "Second displayed slide")

    def test_workbook_shared_strings_inline_and_formulas(self):
        path = self.root / "sample.xlsx"
        package(path, {
            "xl/workbook.xml": '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Controls" r:id="r1"/></sheets></workbook>''',
            "xl/_rels/workbook.xml.rels": '''<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>''',
            "xl/sharedStrings.xml": '''<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Revocation</t></si></sst>''',
            "xl/worksheets/sheet1.xml": '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="2"><c r="A2" t="s"><v>0</v></c><c r="B2" t="inlineStr"><is><t>Incomplete</t></is></c><c r="C2"><f>SUM(C1)</f><v>24</v></c></row><row r="3"><c r="A3"><f>1+2</f></c></row></sheetData></worksheet>''',
        })
        result = list(units(path))
        self.assertEqual(result[0].locator, "sheet 'Controls', row 2")
        self.assertIn("A2=Revocation", result[0].text)
        self.assertIn("B2=Incomplete", result[0].text)
        self.assertIn("formula =SUM(C1); cached value=24", result[0].text)
        self.assertIn("[not available]", result[1].text)

    @unittest.skipUnless(shutil.which("pdftotext"), "Actual PDF extraction requires installed Poppler")
    def test_actual_pdf_native_extractor(self):
        path = self.root / "sample.pdf"
        simple_pdf(path)
        result = list(units(path))
        self.assertEqual(result[0].locator, "page 1")
        self.assertIn("Customer identifiers", result[0].text)

    def test_empty_and_corrupt_and_legacy_are_reported(self):
        sources = self.root / "sources"
        sources.mkdir()
        (sources / "broken.docx").write_text("not a zip")
        (sources / "old.ppt").write_bytes(b"legacy binary")
        (sources / "empty.txt").write_text("")
        with Store(self.root / "data") as store:
            report = ingest(store, sources)
            self.assertEqual(report["failed"], 1)
            self.assertEqual(report["unsupported"], 1)
            self.assertEqual(report["needs_ocr"], 1)
            self.assertEqual(store.status()["current_chunks"], 0)

    def test_chunker_retains_long_token_and_overlap(self):
        value = "x" * 4000
        result = list(chunks(Unit("page 1", value), size=500, overlap=50))
        self.assertTrue(all(len(x.text) <= 500 for x in result))
        self.assertEqual(result[-1].text[-10:], value[-10:])
        with self.assertRaises(ValueError):
            list(chunks(Unit("p", "text"), size=200, overlap=200))


if __name__ == "__main__":
    unittest.main()
