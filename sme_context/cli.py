from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from .context import answer, bundle
from .ingest import ingest
from .semantic import Ollama, Qdrant, hybrid_search, sync_vectors
from .store import Store, restore, writer_lock


def parser():
    p = argparse.ArgumentParser(description="Local SME evidence library and persistent graph")
    p.add_argument("--data", default="~/.sme-context", help="Persistent local directory; keep outside Git and network shares")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    sub.add_parser("jobs", help="Show persisted UI processing jobs")
    doctor = sub.add_parser("doctor")
    doctor.add_argument("--services", action="store_true", help="Inspect local Ollama model identity and reported GPU allocation")
    doctor.add_argument("--embedding-model", default="embeddinggemma")
    files = sub.add_parser("files")
    files.add_argument("--status")
    files.add_argument("--limit", type=int, default=100)
    files.add_argument("--offset", type=int, default=0)
    source = sub.add_parser("source")
    source.add_argument("document_id", type=int)
    source.add_argument("--owner")
    source.add_argument("--as-of")
    source.add_argument("--authority", choices=["unreviewed", "working", "approved", "reference", "superseded"], default="unreviewed")
    source.add_argument("--notes", default="")
    move = sub.add_parser("root-move")
    move.add_argument("root_id")
    move.add_argument("directory")
    ing = sub.add_parser("ingest")
    ing.add_argument("directory")
    ing.add_argument("--label")
    ing.add_argument("--prune", action="store_true", help="Retire missing sources only after a complete scan")
    ing.add_argument("--verify-hashes", action="store_true")
    ing.add_argument("--chunk-size", type=int, default=1800)
    ing.add_argument("--overlap", type=int, default=200)
    ing.add_argument("--max-file-mb", type=int, default=1024)
    ing.add_argument("--watch-seconds", type=int, default=0, help="Repeat local scans until Ctrl-C; no scheduled service is installed")
    for name in ("search", "bundle", "ask"):
        q = sub.add_parser(name)
        q.add_argument("query")
        q.add_argument("--mode", choices=["lexical", "hybrid"], default="lexical")
        q.add_argument("--limit", type=int, default=8)
        q.add_argument("--root", help="Root UUID from status")
        q.add_argument("--embedding-model", default="embeddinggemma")
        q.add_argument("--ollama-url", default="http://127.0.0.1:11434")
        q.add_argument("--qdrant-url", default="http://127.0.0.1:6333")
        q.add_argument("--require-metal", action="store_true", help="Require observed Apple Silicon GPU offload for embedding queries")
        if name != "search":
            q.add_argument("--budget", type=int, default=18000)
            q.add_argument("--output", help="Write Markdown; JSON metadata remains on stdout")
        if name == "ask":
            q.add_argument("--chat-model", required=True, help="An already installed LOCAL Ollama model")
    entity = sub.add_parser("entity")
    entity.add_argument("label")
    entity.add_argument("--kind", default="concept")
    entity.add_argument("--alias", action="append", default=[])
    entity.add_argument("--notes", default="")
    glossary = sub.add_parser("glossary")
    glossary.add_argument("file", help="JSON array of {kind,label,aliases,notes}; mentions only, not inferred facts")
    assertion = sub.add_parser("assert")
    assertion.add_argument("subject")
    assertion.add_argument("predicate")
    choice = assertion.add_mutually_exclusive_group(required=True)
    choice.add_argument("--object")
    choice.add_argument("--literal")
    assertion.add_argument("--evidence", required=True, help="Current passage UUID from search")
    assertion.add_argument("--status", choices=["proposed", "verified", "withdrawn"], default="proposed")
    assertion.add_argument("--valid-from")
    assertion.add_argument("--valid-to")
    assertion.add_argument("--reviewer")
    review = sub.add_parser("review")
    review.add_argument("assertion_id")
    review.add_argument("--status", choices=["proposed", "verified", "withdrawn"], required=True)
    review.add_argument("--reviewer", required=True)
    graph = sub.add_parser("graph")
    graph.add_argument("entity")
    graph.add_argument("--hops", type=int, default=1)
    graph.add_argument("--as-of")
    graph.add_argument("--include-proposed", action="store_true")
    vector = sub.add_parser("vector-sync")
    vector.add_argument("--embedding-model", default="embeddinggemma")
    vector.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    vector.add_argument("--qdrant-url", default="http://127.0.0.1:6333")
    vector.add_argument("--batch-size", type=int, help="Default: hardware-aware 8–64 inputs per embedding batch")
    vector.add_argument("--require-metal", action="store_true")
    vector.add_argument("--limit", type=int)
    vector.add_argument("--new-model", action="store_true")
    backup = sub.add_parser("backup")
    backup.add_argument("destination")
    recover = sub.add_parser("restore")
    recover.add_argument("source")
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    return p


def run(args):
    if args.command == "restore":
        return restore(args.source, args.data)
    if args.command == "serve":
        from .server import serve
        return serve(args.data, args.port)
    if args.command == "doctor":
        import sqlite3
        from .hardware import hardware, offload
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE test USING fts5(text)")
        result = {"python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version, "fts5": True, "hardware": hardware(),
                "pdftotext": shutil.which("pdftotext"), "ollama": shutil.which("ollama"),
                "note": "Office/keyword/graph need no extra Python packages. PDF needs pdftotext or the optional pypdf extra. Services are contacted only by explicit semantic/ask commands."}
        if args.services:
            client = Ollama(model=args.embedding_model)
            result["embedding_identity"] = client.identity()
            result["acceleration"] = offload(client)
        return result
    mutations = {"init", "ingest", "entity", "glossary", "assert", "review", "source", "root-move", "vector-sync", "backup"}
    lock = writer_lock(Path(args.data).expanduser()) if args.command in mutations else contextlib.nullcontext()
    with lock, Store(args.data) as store:
        if args.command in {"init", "status"}:
            return store.status()
        if args.command == "jobs":
            from .jobs import list_jobs
            return list_jobs(store)
        if args.command == "files":
            return store.documents(args.status, args.limit, args.offset)
        if args.command == "source":
            return store.annotate_source(args.document_id, owner=args.owner, as_of=args.as_of, authority=args.authority, notes=args.notes)
        if args.command == "root-move":
            return store.move_root(args.root_id, args.directory)
        if args.command == "ingest":
            if args.watch_seconds < 0 or 0 < args.watch_seconds < 5:
                raise ValueError("Watch interval must be 0 (off) or at least 5 seconds")
            while True:
                report = ingest(store, args.directory, label=args.label, prune=args.prune, verify_hashes=args.verify_hashes,
                    chunk_size=args.chunk_size, overlap=args.overlap, max_file_mb=args.max_file_mb,
                    progress=lambda value: print(json.dumps(value), file=sys.stderr, flush=True))
                if not args.watch_seconds:
                    return report
                print(json.dumps(report), flush=True)
                time.sleep(args.watch_seconds)
        if args.command == "entity":
            return store.add_entity(args.kind, args.label, args.alias, args.notes)
        if args.command == "glossary":
            entries = json.loads(Path(args.file).read_text(encoding="utf-8"))
            if not isinstance(entries, list) or len(entries) > 10000:
                raise ValueError("Glossary must be a JSON array with at most 10,000 entities")
            ids = []
            for entry in entries:
                ids.append(store.add_entity(entry.get("kind", "concept"), entry["label"], entry.get("aliases", []), entry.get("notes", ""))["id"])
            return {"imported": len(ids), "entity_ids": ids, "meaning": "Matched mentions only; business relationships require sourced assertions."}
        if args.command == "assert":
            return {"assertion_id": store.assert_fact(args.subject, args.predicate, args.evidence, args.object, args.literal,
                     args.status, args.valid_from, args.valid_to, args.reviewer)}
        if args.command == "review":
            return store.review_assertion(args.assertion_id, args.status, args.reviewer)
        if args.command == "graph":
            return store.graph(args.entity, args.hops, args.as_of, args.include_proposed)
        if args.command == "backup":
            return {"backup": store.backup(args.destination)}
        if args.command == "vector-sync":
            from .hardware import hardware
            return sync_vectors(store, Ollama(args.ollama_url, args.embedding_model, require_metal=args.require_metal), Qdrant(args.qdrant_url),
                                batch_size=args.batch_size or hardware()["recommended_embedding_batch"], limit=args.limit, new_model=args.new_model)
        if args.command in {"search", "bundle", "ask"}:
            hits = hybrid_search(store, args.query, Ollama(args.ollama_url, args.embedding_model, require_metal=args.require_metal), Qdrant(args.qdrant_url), limit=args.limit, root=args.root) if args.mode == "hybrid" else store.search(args.query, args.limit, args.root)
            if args.command == "search":
                return hits
            result = bundle(store, args.query, hits, char_budget=args.budget, root=args.root)
            if args.command == "ask":
                result["draft"] = answer(Ollama(args.ollama_url, model=args.chat_model, require_metal=args.require_metal), args.chat_model, result)
            if args.output:
                destination = Path(args.output).expanduser()
                # Never overwrite a source file or an existing export by accident.
                value = result["draft"]["answer"] if args.command == "ask" else result["markdown"]
                with destination.open("x", encoding="utf-8") as f:
                    f.write(value)
                result["output"] = str(destination.resolve())
            return result
    raise ValueError("Unknown command")


def main():
    args = parser().parse_args()
    try:
        result = run(args)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        if isinstance(result, dict) and (result.get("failed") or result.get("scan_errors")):
            raise SystemExit(2)
    except KeyboardInterrupt:
        print("Stopped; committed work is retained. Run the same command to resume.", file=sys.stderr)
        raise SystemExit(130)
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        print(f"sme: {exc}", file=sys.stderr)
        raise SystemExit(2)
