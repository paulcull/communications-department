# Local context store validation

Application v0.1.0; authoring pack v1.3. Checked 3 December 2026 on macOS arm64, Python 3.14.3 and SQLite 3.51.2 with Poppler available.

## Executed checks

`python3 -m unittest discover -s tests -v` passed **37 tests**. The suite uses temporary stores and fictional inputs. It covers:

- Durable UI job queue, real worker subprocesses, running pause/resume, queued cancellation, interrupted-state recovery and processing-token checks.
- Cross-process CLI ingestion, search, entity/claim curation, context export, backup and restore with no model runtime.
- DOCX paragraph/table text, PPTX presentation order and speaker notes, XLSX shared/inline strings and formula caches, and actual PDF text extraction with the installed Poppler binary. Office inputs are small synthetic OOXML-part fixtures, not a representative real Office corpus.
- Persistence across process/store reopen; unchanged-file skipping; reindexing when chunk configuration changes; byte-identical duplicates with separate source aliases; source retirement.
- Extraction failure, interrupted/retry work, a source modified during extraction, unreadable-directory pruning protection and changed-device pruning protection.
- Reviewed/proposed/withdrawn graph states, review history, effective-date boundaries, ambiguous entity labels, current-source evidence, changed source authority and collection-scoped context.
- Backup checksum/integrity, restore to a new directory, special-character paths, root relocation and stable passage reuse.
- Context-size limits, read-only API dispatch and Host/Origin checks, quoted query tokenisation and no-network/no-model context retrieval.
- Optional API request shapes, vector checkpoint/retry behaviour, stale-point filtering, embedding identity drift, cloud-origin rejection, reported Metal-offload gating and draft citation identifiers using deterministic protocol peers.

The optional-service tests do not use real embedding models, real Qdrant or a GPU. They validate application contracts and failure handling; they do not validate semantic quality, real service compatibility or acceleration performance.

Python compilation, shell-script syntax, UI JavaScript syntax and exact correspondence of the nine authoring modules with the combined prompt were checked. Search/API business logic and processing controls were tested directly; job tests run actual local worker subprocesses including running pause/resume. A live loopback bind was denied by this execution environment, so live HTTP and rendered-browser behaviour were not tested here. The Docker socket and Ollama loopback service were also denied. No permissions or sandbox settings were changed.

## Small synthetic smoke measurement

`python3 scripts/benchmark_store.py --documents 1000 --output docs/benchmark-smoke.json` was run. The JSON is the exact measurement receipt; it includes platform and coverage. It used 1,000 generated Markdown files totalling 2,272,330 bytes, a warm local filesystem and 50 keyword queries. It is not a 50 GB benchmark or a prediction for document parsing/embedding throughput.

The run produced 3,001 current chunks after one source change and a 10,547,784-byte SQLite/WAL footprint. The unchanged refresh skipped all 1,000 files and hashed zero source bytes. The single-file-change refresh indexed exactly one file. Peak process RSS was approximately 40.5 MB in that run. Timing values are in the JSON; they should not be treated as a hardware recommendation for the other Mac Pro.

## Design problems addressed during review

- An existing verified graph fact needs an explicit withdrawal operation; simply inserting a new withdrawn row does not retire the original. The `review` command updates its state and retains review history.
- A scoped context bundle must also scope graph evidence and adjacent passages, not just the first search. This is tested with a foreign-collection fact.
- Source approval belongs to exact bytes. Replaced source content starts unreviewed; stale evidence cannot continue supporting current graph facts.
- A missing mount can resemble an empty collection. The root device is recorded, and changed-device pruning is skipped until an explicit root move/revalidation.
- Budgets must include assertion lines and evidence headers, not just excerpt text. Both are checked before inclusion.
- A successful corpus scan is not one atomic snapshot of every document. Currentness is per committed source; partial scans and unrefreshed sources remain an explicit freshness limit.

## Acceptance on the target Mac Pro

1. Run the core tests and `doctor` using native arm64 Python. Confirm `fts5: true` and PDF support.
2. Import a representative 0.5–2 GB sample with real decks, notes, workbooks, PDFs and scans. Record source bytes, extraction status, current/retained chunks, index bytes, time and memory. Inspect important table and image content against originals.
3. Define 20–30 real questions with known supporting passages. Check retrieval recall, source currency, exact qualifiers and useful context depth. Keyword search needs distinctive terms/aliases; absence of a hit is not proof of absence.
4. Change a document, remove a copy, refresh and confirm stale facts disappear. Restart the process, restore a backup into a new directory and verify search, graph and review history.
5. Expand the sample in stages before the 50 GB import. Estimate disk growth from that actual mix, include retained history and backup space, and monitor failed extraction. No 50 GB pass/fail performance target has yet been agreed or measured.
6. Only if you opt into models: start native offline Ollama and persistent Qdrant, run `vector-sync --require-metal`, inspect `doctor --services`/`ollama ps`, measure batch throughput/memory and test real semantic retrieval. A positive offload field is evidence of GPU allocation, not a throughput benchmark.

## Known boundaries

The default core is functional and tested locally. OCR, visual understanding, complete table reconstruction, legacy binary Office conversion, automatic relationship inference, a GUI for graph curation, multi-user authorisation, packaged macOS distribution, full historical-library snapshots and a 50 GB real-corpus load test are not implemented or validated. Optional model/service paths remain integration code awaiting target-machine acceptance. No bank document corpus or target Mac Pro was available in this session.
