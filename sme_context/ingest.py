"""One-file-at-a-time, resumable ingestion. Originals are read in place."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

from . import extract
from .store import now, stable


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ingest(store, directory, *, label=None, prune=False, verify_hashes=False, chunk_size=1800, overlap=200, max_file_mb=1024, progress=None):
    if chunk_size < 200 or overlap < 0 or overlap >= chunk_size or max_file_mb <= 0:
        raise ValueError("Invalid chunk/overlap/file-size settings")
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("Source root must be an accessible directory; no missing-file pruning performed")
    if root == store.directory or root.is_relative_to(store.directory):
        raise ValueError("The source root cannot be inside the store directory")
    root_id = store.add_root(root, label)
    expected_device = store.db.execute("SELECT device FROM roots WHERE id=?", (root_id,)).fetchone()[0]
    scan_id = str(uuid.uuid4())
    store.db.execute("INSERT INTO scan_runs(id,root_id,started_at) VALUES (?,?,?)", (scan_id, root_id, now()))
    store.db.commit()
    report = {"scan_id": scan_id, "root_id": root_id, "indexed": 0, "reused": 0, "unchanged": 0,
              "failed": 0, "needs_ocr": 0, "unsupported": 0, "skipped_large": 0,
              "deleted": 0, "scan_errors": [], "bytes_hashed": 0}
    patterns = store.patterns()
    def scan_error(error):
        report["scan_errors"].append(str(error))

    for parent, dirs, files in os.walk(root, onerror=scan_error, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(parent) / d).is_symlink()
                         and not (Path(parent) / d).resolve().is_relative_to(store.directory))
        for filename in sorted(files):
            path = Path(parent) / filename
            suffix = path.suffix.lower()
            if path.is_symlink() or filename.startswith((".", "~$")) or suffix not in extract.SUPPORTED | extract.LEGACY:
                continue
            rel = str(path.relative_to(root))
            pipeline = json.dumps({"extractor": extract.VERSION, "format": suffix,
                "chunk_size": chunk_size, "overlap": overlap,
                "pdf_backend": shutil.which("pdftotext") or "pypdf"}, sort_keys=True)
            old = store.db.execute("SELECT * FROM documents WHERE root_id=? AND rel_path=?", (root_id, rel)).fetchone()
            store.db.execute("INSERT INTO documents(root_id,rel_path,status,last_seen) VALUES (?,?,'pending',?) ON CONFLICT(root_id,rel_path) DO UPDATE SET last_seen=excluded.last_seen", (root_id, rel, scan_id))
            store.db.commit()
            try:
                before = path.stat()
                if suffix in extract.LEGACY:
                    store.db.execute("UPDATE documents SET status='unsupported',error='Convert legacy Office format to .pptx/.docx/.xlsx' WHERE root_id=? AND rel_path=?", (root_id, rel))
                    store.db.commit()
                    report["unsupported"] += 1
                    if progress:
                        progress({"path": rel, "status": "unsupported"})
                    continue
                if before.st_size > max_file_mb * 1024**2:
                    store.db.execute("UPDATE documents SET status='skipped_large',error='Exceeds configured max-file-mb' WHERE root_id=? AND rel_path=?", (root_id, rel))
                    store.db.commit()
                    report["skipped_large"] += 1
                    if progress:
                        progress({"path": rel, "status": "skipped_large"})
                    continue
                if old and old["status"] == "ready" and old["size"] == before.st_size and old["mtime_ns"] == before.st_mtime_ns and not verify_hashes:
                    previous = store.db.execute("SELECT extractor FROM revisions WHERE id=?", (old["revision_id"],)).fetchone()
                    if previous and previous[0] == pipeline:
                        report["unchanged"] += 1
                        if progress:
                            progress({"path": rel, "status": "unchanged"})
                        continue
                sha = digest(path)
                report["bytes_hashed"] += before.st_size
                revision = stable(sha + pipeline)
                existing = store.db.execute("SELECT * FROM revisions WHERE id=? AND state='ready'", (revision,)).fetchone()
                warnings = ["Text-only extraction: images/charts/embedded objects are not interpreted; inspect originals for visual evidence."]
                if suffix == ".xlsx":
                    warnings += ["Cell coordinates and raw values retained; date/number formatting is not applied. Formulas are shown with cached values and are not recalculated."]
                if suffix == ".docx":
                    warnings += ["Paragraph locators include table paragraphs; table geometry, tracked revisions, headers and footnotes are not reconstructed."]
                store.db.execute("UPDATE documents SET status='indexing',error=NULL WHERE root_id=? AND rel_path=?", (root_id, rel))
                store.db.commit()
                if progress:
                    progress({"path": rel, "status": "indexing"})
                if not existing:
                    store.db.execute("INSERT OR IGNORE INTO revisions(id,sha256,extractor,state,created_at) VALUES (?,?,?,'staging',?)", (revision, sha, pipeline, now()))
                    store.db.execute("DELETE FROM chunks WHERE revision_id=?", (revision,))
                    ordinal, unit_count, empty_count = 0, 0, 0
                    for unit in extract.units(path):
                        if not unit.text.strip():
                            empty_count += 1
                            continue
                        unit_count += 1
                        for part in extract.chunks(unit, chunk_size, overlap):
                            ordinal += 1
                            chunk_id = stable(revision + ":" + str(ordinal))
                            store.db.execute("INSERT INTO chunks(id,revision_id,ordinal,locator,text) VALUES (?,?,?,?,?)", (chunk_id, revision, ordinal, part.locator, part.text))
                            store.mention(chunk_id, part.text, patterns)
                            if ordinal % 100 == 0:
                                store.db.commit()
                    if empty_count:
                        warnings.append(f"{empty_count} empty text units: image-only or blank; OCR/visual review may be needed.")
                    after = path.stat()
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise ValueError("Source changed while extracting; retry when the source is stable")
                    store.db.execute("UPDATE revisions SET state='ready',units=?,warnings=? WHERE id=?", (unit_count, json.dumps(warnings), revision))
                else:
                    warnings = json.loads(existing["warnings"])
                    unit_count = existing["units"]
                    after = path.stat()
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise ValueError("Source changed while hashing; retry")
                    report["reused"] += 1
                status = "ready" if unit_count else "needs_ocr"
                store.db.execute("UPDATE documents SET size=?,mtime_ns=?,sha256=?,revision_id=?,status=?,warnings=?,error=NULL WHERE root_id=? AND rel_path=?",
                                 (after.st_size, after.st_mtime_ns, sha, revision, status, json.dumps(warnings), root_id, rel))
                store.db.commit()
                report["indexed" if unit_count else "needs_ocr"] += 1
                if progress:
                    progress({"path": rel, "status": status, "revision": revision})
            except Exception as exc:
                store.db.rollback()
                store.db.execute("UPDATE documents SET status='error',error=? WHERE root_id=? AND rel_path=?", (str(exc)[:2000], root_id, rel))
                store.db.commit()
                report["failed"] += 1
                if progress:
                    progress({"path": rel, "status": "error", "error": str(exc)})
    if prune and not report["scan_errors"] and expected_device == root.stat().st_dev:
        cursor = store.db.execute("UPDATE documents SET status='deleted' WHERE root_id=? AND last_seen<>? AND status<>'deleted'", (root_id, scan_id))
        report["deleted"] = cursor.rowcount
    elif prune:
        report["prune_skipped"] = "Enumeration errors or changed root device; no missing documents retired. For an intentional move use root-move, then rescan."
    store.db.execute("UPDATE scan_runs SET finished_at=?,report=? WHERE id=?", (now(), json.dumps(report), scan_id))
    store.db.commit()
    return report
