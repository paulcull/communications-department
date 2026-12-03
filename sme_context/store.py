"""SQLite is the authoritative local graph, catalogue and evidence store."""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path

SCHEMA_VERSION = 1
ACTIVE = "EXISTS (SELECT 1 FROM documents d WHERE d.revision_id=c.revision_id AND d.status='ready' AND NOT EXISTS (SELECT 1 FROM source_meta sm WHERE sm.document_id=d.id AND sm.sha256=d.sha256 AND sm.authority='superseded'))"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def stable(value):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, value))


def tokens(query):
    return re.findall(r"\w+", query, re.UNICODE)[:24]


def fts_query(query, join="OR"):
    return f" {join} ".join('"' + x.replace('"', '""') + '"' for x in tokens(query))


@contextlib.contextmanager
def writer_lock(directory):
    """OS releases this advisory lock if the process dies; no stale PID cleanup."""
    Path(directory).mkdir(parents=True, exist_ok=True)
    with (Path(directory) / "writer.lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                if f.seek(0, 2) == 0:
                    f.write(b"0")
                    f.flush()
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another SME writer is running; retry after it finishes") from exc
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS roots(
 id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, label TEXT NOT NULL, device INTEGER);
CREATE TABLE IF NOT EXISTS revisions(
 id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, extractor TEXT NOT NULL,
 state TEXT NOT NULL, created_at TEXT NOT NULL, units INTEGER DEFAULT 0,
 warnings TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS documents(
 id INTEGER PRIMARY KEY, root_id TEXT NOT NULL REFERENCES roots(id),
 rel_path TEXT NOT NULL, size INTEGER, mtime_ns INTEGER, sha256 TEXT,
 revision_id TEXT REFERENCES revisions(id), status TEXT NOT NULL,
 warnings TEXT NOT NULL DEFAULT '[]', error TEXT, last_seen TEXT,
 UNIQUE(root_id,rel_path));
CREATE INDEX IF NOT EXISTS documents_revision ON documents(revision_id,status);
CREATE INDEX IF NOT EXISTS documents_root_status ON documents(root_id,status);
CREATE TABLE IF NOT EXISTS source_meta(
 document_id INTEGER NOT NULL REFERENCES documents(id), sha256 TEXT NOT NULL,
 owner TEXT, as_of TEXT, authority TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(document_id,sha256));
CREATE TABLE IF NOT EXISTS chunks(
 id TEXT UNIQUE NOT NULL, revision_id TEXT NOT NULL REFERENCES revisions(id),
 ordinal INTEGER NOT NULL, locator TEXT NOT NULL, text TEXT NOT NULL,
 UNIQUE(revision_id,ordinal));
CREATE INDEX IF NOT EXISTS chunks_revision ON chunks(revision_id,ordinal);
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
 text, content='chunks', content_rowid='rowid', tokenize='unicode61');
CREATE TRIGGER IF NOT EXISTS chunk_insert AFTER INSERT ON chunks BEGIN
 INSERT INTO chunk_fts(rowid,text) VALUES(new.rowid,new.text); END;
CREATE TRIGGER IF NOT EXISTS chunk_delete AFTER DELETE ON chunks BEGIN
 INSERT INTO chunk_fts(chunk_fts,rowid,text) VALUES('delete',old.rowid,old.text); END;
CREATE TABLE IF NOT EXISTS entities(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
 UNIQUE(kind,label));
CREATE TABLE IF NOT EXISTS aliases(
 entity_id TEXT NOT NULL REFERENCES entities(id), alias TEXT NOT NULL,
 PRIMARY KEY(entity_id,alias));
CREATE TABLE IF NOT EXISTS mentions(
 entity_id TEXT NOT NULL REFERENCES entities(id), chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
 PRIMARY KEY(entity_id,chunk_id));
CREATE INDEX IF NOT EXISTS mentions_chunk ON mentions(chunk_id);
CREATE TABLE IF NOT EXISTS assertions(
 id TEXT PRIMARY KEY, subject TEXT NOT NULL REFERENCES entities(id), predicate TEXT NOT NULL,
 object TEXT REFERENCES entities(id), literal TEXT,
 evidence TEXT NOT NULL REFERENCES chunks(id), status TEXT NOT NULL,
 valid_from TEXT, valid_to TEXT, reviewer TEXT, created_at TEXT NOT NULL,
 CHECK((object IS NULL) != (literal IS NULL)),
 CHECK(status IN ('proposed','verified','withdrawn')));
CREATE INDEX IF NOT EXISTS assertions_subject ON assertions(subject,status);
CREATE INDEX IF NOT EXISTS assertions_object ON assertions(object,status);
CREATE TABLE IF NOT EXISTS assertion_reviews(
 id INTEGER PRIMARY KEY, assertion_id TEXT NOT NULL REFERENCES assertions(id),
 old_status TEXT NOT NULL, new_status TEXT NOT NULL, reviewer TEXT NOT NULL, reviewed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vector_state(
 chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
 collection TEXT NOT NULL, state TEXT NOT NULL, error TEXT,
 PRIMARY KEY(chunk_id,collection));
CREATE INDEX IF NOT EXISTS vector_state_collection ON vector_state(collection,state);
CREATE TABLE IF NOT EXISTS scan_runs(
 id TEXT PRIMARY KEY, root_id TEXT NOT NULL REFERENCES roots(id), started_at TEXT NOT NULL,
 finished_at TEXT, report TEXT);
CREATE TABLE IF NOT EXISTS processing_jobs(
 id TEXT PRIMARY KEY, directory TEXT NOT NULL, label TEXT, prune INTEGER NOT NULL,
 verify_hashes INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, pid INTEGER,
 processed INTEGER NOT NULL DEFAULT 0, last_path TEXT, report TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS job_events(
 id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES processing_jobs(id),
 created_at TEXT NOT NULL, event TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS job_events_job ON job_events(job_id,id);
"""


class Store:
    def __init__(self, directory):
        self.directory = Path(directory).expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.directory / "context.sqlite3"
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA cache_size=-32768")
        self.db.execute("PRAGMA temp_store=FILE")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version not in {0, SCHEMA_VERSION}:
            self.db.close()
            raise RuntimeError(f"Unsupported database schema {version}; no migration was performed")
        # Existing readers do not execute DDL or take a write lock.
        if version == 0:
            self.db.executescript(SCHEMA)
            self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('store_id',?)", (json.dumps(str(uuid.uuid4())),))
            self.db.commit()
            if os.name != "nt":
                for path in self.directory.glob("context.sqlite3*"):
                    path.chmod(0o600)

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def get_meta(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_meta(self, key, value):
        self.db.execute("INSERT INTO meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    def roots(self):
        return [dict(x) for x in self.db.execute("SELECT * FROM roots ORDER BY label")]

    def add_root(self, path, label=None):
        path = str(Path(path).expanduser().resolve())
        root_id = stable(path)
        self.db.execute("INSERT OR IGNORE INTO roots VALUES (?,?,?,?)", (root_id, path, label or Path(path).name, Path(path).stat().st_dev))
        self.db.commit()
        return self.db.execute("SELECT id FROM roots WHERE path=?", (path,)).fetchone()[0]

    def move_root(self, root_id, directory):
        directory = Path(directory).expanduser().resolve()
        if not directory.is_dir():
            raise ValueError("New root must be an accessible directory")
        if not self.db.execute("SELECT 1 FROM roots WHERE id=?", (root_id,)).fetchone():
            raise ValueError("Unknown source root UUID")
        self.db.execute("UPDATE roots SET path=?,device=? WHERE id=?", (str(directory), directory.stat().st_dev, root_id))
        self.db.execute("UPDATE documents SET status='pending' WHERE root_id=? AND status<>'deleted'", (root_id,))
        self.db.commit()
        return {"root_id": root_id, "path": str(directory), "next_step": "Run ingest on this directory to validate current source hashes. Existing chunk IDs and source annotations are reused for unchanged bytes."}

    def sources(self, revision, root=None):
        sql = """SELECT d.*,r.path AS root_path,r.label,sm.owner,sm.as_of,coalesce(sm.authority,'unreviewed') AS authority
        FROM documents d JOIN roots r ON r.id=d.root_id
        LEFT JOIN source_meta sm ON sm.document_id=d.id AND sm.sha256=d.sha256
        WHERE d.revision_id=? AND d.status='ready' AND coalesce(sm.authority,'unreviewed')<>'superseded'"""
        args = [revision]
        if root:
            sql += " AND d.root_id=?"
            args.append(root)
        return [{"document_id": r["id"], "root": r["label"], "path": str(Path(r["root_path"]) / r["rel_path"]),
                 "sha256": r["sha256"], "authority": r["authority"], "owner": r["owner"], "as_of": r["as_of"],
                 "coverage": "text_only", "warnings": json.loads(r["warnings"])}
                for r in self.db.execute(sql + " ORDER BY d.id LIMIT 20", args)]

    def passage(self, chunk_id, root=None):
        row = self.db.execute("SELECT * FROM chunks c WHERE c.id=? AND " + ACTIVE, (chunk_id,)).fetchone()
        if not row:
            return None
        sources = self.sources(row["revision_id"], root)
        return dict(row) | {"sources": sources} if sources else None

    def search(self, query, limit=10, root=None):
        if not 1 <= limit <= 100:
            raise ValueError("Search limit must be 1–100")
        expression = fts_query(query)
        if not expression:
            return []
        active = ACTIVE
        args = [expression]
        if root:
            active = active[:-1] + " AND d.root_id=?)"
            args.append(root)
        rows = self.db.execute("""SELECT c.id,bm25(chunk_fts) AS score FROM chunk_fts
          JOIN chunks c ON c.rowid=chunk_fts.rowid WHERE chunk_fts MATCH ? AND """ + active + " ORDER BY score,c.id LIMIT ?", args + [limit])
        return [self.passage(row["id"], root) | {"score": row["score"], "retrieval": "lexical"} for row in rows]

    def patterns(self):
        return [(r["entity_id"], re.compile(r"(?<!\w)" + re.escape(r["alias"]) + r"(?!\w)", re.I))
                for r in self.db.execute("SELECT entity_id,alias FROM aliases")]

    def mention(self, chunk_id, value, patterns):
        for entity_id, pattern in patterns:
            if pattern.search(value):
                self.db.execute("INSERT OR IGNORE INTO mentions VALUES (?,?)", (entity_id, chunk_id))

    def entity(self, value):
        row = self.db.execute("SELECT * FROM entities WHERE id=?", (value,)).fetchone()
        if row:
            return dict(row)
        rows = list(self.db.execute("SELECT * FROM entities WHERE label=? COLLATE NOCASE LIMIT 2", (value,)))
        if len(rows) > 1:
            raise ValueError("Ambiguous entity label; use its UUID")
        if rows:
            return dict(rows[0])
        return None

    def add_entity(self, kind, label, aliases=(), notes=""):
        label = label.strip()
        if not label.strip() or len(label) > 200 or not re.fullmatch(r"[a-z_]{2,40}", kind):
            raise ValueError("Use a non-empty label <=200 characters and a lowercase entity kind")
        entity_id = stable(kind + ":" + label.casefold())
        names = list(dict.fromkeys([label.strip(), *aliases]))
        if len(names) > 20 or any(not x.strip() or len(x) > 200 for x in names):
            raise ValueError("Use at most 20 non-empty aliases, each <=200 characters")
        self.db.execute("INSERT INTO entities VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET notes=excluded.notes", (entity_id, kind, label, notes))
        for alias in names:
            self.db.execute("INSERT OR IGNORE INTO aliases VALUES (?,?)", (entity_id, alias))
            expression = fts_query(alias, "AND")
            if not expression:
                continue
            pattern = [(entity_id, re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.I))]
            for row in self.db.execute("SELECT c.id,c.text FROM chunk_fts JOIN chunks c ON c.rowid=chunk_fts.rowid WHERE chunk_fts MATCH ? AND " + ACTIVE, (expression,)):
                self.mention(row["id"], row["text"], pattern)
        self.db.commit()
        return self.entity(entity_id)

    def documents(self, status=None, limit=100, offset=0):
        if not 1 <= limit <= 1000 or offset < 0:
            raise ValueError("Use limit 1–1000 and offset >=0")
        sql = "SELECT d.*,r.path AS root_path,r.label FROM documents d JOIN roots r ON r.id=d.root_id"
        rows = self.db.execute(sql + (" WHERE d.status=?" if status else "") + " ORDER BY d.id LIMIT ? OFFSET ?",
                               ([status] if status else []) + [limit, offset])
        return [dict(r) | {"warnings": json.loads(r["warnings"])} for r in rows]

    def annotate_source(self, document_id, *, owner=None, as_of=None, authority="unreviewed", notes=""):
        if authority not in {"unreviewed", "working", "approved", "reference", "superseded"}:
            raise ValueError("Unknown authority label")
        if as_of:
            dt.date.fromisoformat(as_of)
        row = self.db.execute("SELECT sha256 FROM documents WHERE id=? AND status='ready'", (document_id,)).fetchone()
        if not row:
            raise ValueError("Source must be a current, successfully indexed document")
        self.db.execute("INSERT INTO source_meta VALUES (?,?,?,?,?,?) ON CONFLICT(document_id,sha256) DO UPDATE SET owner=excluded.owner,as_of=excluded.as_of,authority=excluded.authority,notes=excluded.notes",
                        (document_id, row[0], owner, as_of, authority, notes))
        self.db.commit()
        return {"document_id": document_id, "sha256": row[0], "authority": authority}

    def assert_fact(self, subject, predicate, evidence, object=None, literal=None, status="proposed", valid_from=None, valid_to=None, reviewer=None):
        subj = self.entity(subject)
        obj = self.entity(object) if object else None
        if not subj or (object and not obj) or not self.passage(evidence):
            raise ValueError("Subject/object entities and current evidence passage must exist")
        if (object is None) == (literal is None) or not re.fullmatch(r"[a-z_]{2,60}", predicate):
            raise ValueError("Provide exactly one object or literal and a lowercase predicate")
        if status not in {"proposed", "verified", "withdrawn"} or (status == "verified" and (not reviewer or not reviewer.strip())):
            raise ValueError("Verified assertions require an explicit reviewer")
        for value in (valid_from, valid_to):
            if value:
                dt.date.fromisoformat(value)
        if valid_from and valid_to and valid_to <= valid_from:
            raise ValueError("valid_to must be later than valid_from (exclusive end date)")
        record = (str(uuid.uuid4()), subj["id"], predicate, obj["id"] if obj else None, literal, evidence, status, valid_from, valid_to, reviewer, now())
        self.db.execute("INSERT INTO assertions VALUES (?,?,?,?,?,?,?,?,?,?,?)", record)
        self.db.commit()
        return record[0]

    def review_assertion(self, assertion_id, status, reviewer):
        if status not in {"proposed", "verified", "withdrawn"} or not reviewer.strip():
            raise ValueError("Supply a review status and explicit reviewer")
        row = self.db.execute("SELECT a.*,c.revision_id FROM assertions a JOIN chunks c ON c.id=a.evidence WHERE a.id=?", (assertion_id,)).fetchone()
        if not row:
            raise ValueError("Unknown assertion ID")
        if status == "verified" and not self.passage(row["evidence"]):
            raise ValueError("Cannot verify an assertion with retired source evidence")
        self.db.execute("INSERT INTO assertion_reviews(assertion_id,old_status,new_status,reviewer,reviewed_at) VALUES (?,?,?,?,?)", (assertion_id, row["status"], status, reviewer, now()))
        self.db.execute("UPDATE assertions SET status=?,reviewer=? WHERE id=?", (status, reviewer, assertion_id))
        self.db.commit()
        return {"assertion_id": assertion_id, "old_status": row["status"], "status": status, "reviewer": reviewer}

    def graph(self, entity, hops=1, as_of=None, include_proposed=False):
        if not 0 <= hops <= 3:
            raise ValueError("Graph hops must be 0–3")
        date = as_of or dt.date.today().isoformat()
        dt.date.fromisoformat(date)
        start = self.entity(entity)
        if not start:
            return {"entities": [], "assertions": [], "mentions": [], "as_of": date}
        nodes, edges, frontier = {start["id"]: start}, {}, {start["id"]}
        statuses = "('verified','proposed')" if include_proposed else "('verified')"
        for _ in range(hops):
            following = set()
            for node in frontier:
                rows = self.db.execute("""SELECT a.* FROM assertions a JOIN chunks c ON c.id=a.evidence
                 WHERE (a.subject=? OR a.object=?) AND a.status IN """ + statuses + """
                 AND (a.valid_from IS NULL OR a.valid_from<=?) AND (a.valid_to IS NULL OR a.valid_to>?)
                 AND """ + ACTIVE + " LIMIT 200", (node, node, date, date))
                for row in rows:
                    edge = dict(row)
                    edges[edge["id"]] = edge
                    for target in (edge["subject"], edge["object"]):
                        if target and target not in nodes and len(nodes) < 200:
                            nodes[target] = self.entity(target)
                            following.add(target)
            frontier = following
        mentions = []
        for node in nodes:
            for r in self.db.execute("SELECT c.id FROM mentions m JOIN chunks c ON c.id=m.chunk_id WHERE m.entity_id=? AND " + ACTIVE + " LIMIT 20", (node,)):
                mentions.append({"entity": node, "chunk_id": r["id"], "kind": "mentions_not_proof"})
        return {"entities": list(nodes.values()), "assertions": list(edges.values()), "mentions": mentions, "as_of": date,
                "limits": "Up to 200 nodes; 200 adjacent assertions per node; 20 mentions per node. Current-source evidence only."}

    def status(self):
        return {
            "store": str(self.directory), "schema": SCHEMA_VERSION,
            "documents": {r[0]: r[1] for r in self.db.execute("SELECT status,count(*) FROM documents GROUP BY status")},
            "current_chunks": self.db.execute("SELECT count(*) FROM chunks c WHERE " + ACTIVE).fetchone()[0],
            "retained_chunks": self.db.execute("SELECT count(*) FROM chunks").fetchone()[0],
            "retained_revisions": self.db.execute("SELECT count(*) FROM revisions").fetchone()[0],
            "catalogued_source_bytes": self.db.execute("SELECT coalesce(sum(size),0) FROM documents WHERE status='ready'").fetchone()[0],
            "entities": self.db.execute("SELECT count(*) FROM entities").fetchone()[0],
            "assertions": {r[0]: r[1] for r in self.db.execute("SELECT status,count(*) FROM assertions GROUP BY status")},
            "vectors": {r[0]: r[1] for r in self.db.execute("SELECT state,count(*) FROM vector_state GROUP BY state")},
            "database_bytes": sum(p.stat().st_size for p in self.directory.glob("context.sqlite3*")),
            "vector_config": self.get_meta("vector_config"), "roots": self.roots(),
            "freshness": "Current means each source's last committed successful ingestion; scans can be partial and sources are not watched in real time.",
        }

    def backup(self, destination):
        target = Path(destination).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=False, mode=0o700)
        with contextlib.closing(sqlite3.connect(target / "context.sqlite3")) as backup:
            self.db.backup(backup)
            if backup.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup integrity check failed")
        if os.name != "nt":
            (target / "context.sqlite3").chmod(0o600)
        with (target / "context.sqlite3").open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        (target / "manifest.json").write_text(json.dumps({"schema": SCHEMA_VERSION, "created_at": now(), "sha256": digest,
            "roots": self.roots(), "included": ["catalogue", "extracted text", "FTS index", "graph", "curated assertions"],
            "excluded": ["original source files", "Qdrant derived index", "Ollama models"]}, indent=2), encoding="utf-8")
        return str(target)


def restore(source, destination):
    source, destination = Path(source).resolve(), Path(destination).expanduser().resolve()
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Restore destination must be new or empty")
    manifest = json.loads((source / "manifest.json").read_text())
    with (source / "context.sqlite3").open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != manifest["sha256"]:
            raise ValueError("Backup checksum mismatch")
    from urllib.parse import quote
    with contextlib.closing(sqlite3.connect("file:" + quote(str(source / "context.sqlite3")) + "?mode=ro", uri=True)) as original:
        if original.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or original.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Backup is corrupt or has an unsupported schema")
        destination.mkdir(parents=True, exist_ok=True, mode=0o700)
        with contextlib.closing(sqlite3.connect(destination / "context.sqlite3")) as target, target:
            original.backup(target)
            target.execute("DELETE FROM vector_state")
            target.execute("DELETE FROM meta WHERE key='vector_config'")
            target.execute("UPDATE meta SET value=? WHERE key='store_id'", (json.dumps(str(uuid.uuid4())),))
        if os.name != "nt":
            (destination / "context.sqlite3").chmod(0o600)
    return {"restored": str(destination), "semantic_index": "Rebuild with vector-sync; graph and keyword search are already restored."}
