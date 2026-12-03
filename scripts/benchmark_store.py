"""Reproducible small synthetic smoke benchmark; never a 50 GB capacity claim."""
import argparse
import json
import math
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sme_context.ingest import ingest
from sme_context.store import Store

p = argparse.ArgumentParser()
p.add_argument("--documents", type=int, default=1000)
p.add_argument("--output")
args = p.parse_args()
if not 10 <= args.documents <= 100000:
    p.error("Use 10–100,000 synthetic documents")

def timed(call):
    start = time.perf_counter()
    value = call()
    return value, round(time.perf_counter() - start, 4)

with tempfile.TemporaryDirectory(prefix="sme-benchmark-") as td:
    base = Path(td)
    sources = base / "sources"
    sources.mkdir()
    for i in range(args.documents):
        (sources / f"service-{i:06d}.md").write_text(f"Synthetic service record{i} and topic{i % 25}.\n" +
            (f"Service record{i} provides an identifier capability. Its draft benefit is unvalidated, its pilot is unapproved, and topic{i % 25} needs evidence. " * 16))
    source_bytes = sum(x.stat().st_size for x in sources.iterdir())
    with Store(base / "state") as store:
        first, first_seconds = timed(lambda: ingest(store, sources))
        again, unchanged_seconds = timed(lambda: ingest(store, sources))
        one = sources / "service-000000.md"
        one.write_text(one.read_text() + "\nOne changed proposal with a new caveat.\n")
        changed, changed_seconds = timed(lambda: ingest(store, sources))
        elapsed = []
        for i in range(50):
            start = time.perf_counter()
            hits = store.search(f"record{i % args.documents}")
            assert hits
            elapsed.append((time.perf_counter() - start) * 1000)
        status = store.status()
        result = {
            "kind": "synthetic_smoke_not_capacity_validation", "platform": platform.platform(),
            "python": platform.python_version(), "documents": args.documents, "source_bytes": source_bytes,
            "current_chunks": status["current_chunks"], "database_bytes": status["database_bytes"],
            "initial_seconds": first_seconds, "unchanged_rescan_seconds": unchanged_seconds,
            "one_changed_file_seconds": changed_seconds, "unchanged_files": again["unchanged"],
            "unchanged_rescan_bytes_hashed": again["bytes_hashed"], "changed_files_indexed": changed["indexed"],
            "search_queries": len(elapsed), "search_median_ms": round(statistics.median(elapsed), 3),
            "search_p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * .95) - 1], 3),
            "coverage": "Synthetic Markdown only; warm local filesystem; no real Office corpus, model, OCR or 50 GB load.",
        }
        try:
            import resource
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            result["process_peak_rss_bytes"] = peak if platform.system() == "Darwin" else peak * 1024
        except ImportError:
            pass
        text = json.dumps(result, indent=2)
        if args.output:
            Path(args.output).write_text(text + "\n")
        print(text)
