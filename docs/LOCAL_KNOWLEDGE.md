# Local SME knowledge library

The default mode runs entirely on your Mac Pro with **no LLM, no embedding model, no Ollama and no Docker requirement**. It reads documents, builds a persistent catalogue and graph, searches text and assembles cited context for the communications department. Optional semantic search and drafting are separate, explicitly invoked features.

The implementation is intended for incremental use against a library that may reach 50 GB. A 50 GB real-document workload has **not** been tested. Start with a representative sample and measure extraction coverage, index growth and retrieval quality before the full import.

## Start on the other Mac

Install a native Python 3.11 or newer. On Apple Silicon, use an arm64 Python rather than a Rosetta interpreter. The core has no third-party Python dependencies and can run directly from this checkout.

```sh
git clone https://github.com/paulcull/communications-department.git
cd communications-department
git switch feature/local-sme-context-store
python3 -m sme_context doctor
python3 -m sme_context --data "$HOME/.sme-context" init
```

For PDFs, install Poppler's `pdftotext`, for example with `brew install poppler` if you use Homebrew. Alternatively install the optional pypdf dependency with `python3 -m pip install '.[pdf]'` in your own virtual environment. Office text extraction uses the Python standard library.

Choose a persistent local data directory on an SSD. It can be an attached SSD; it should not be a network share or a folder being synchronised while the database is open. The default is `~/.sme-context`. The original documents stay in their source folders and are never rewritten by ingestion.

```sh
python3 -m sme_context --data "$HOME/.sme-context" ingest "/Volumes/Knowledge/Work" --label "Work library"
python3 -m sme_context --data "$HOME/.sme-context" status
python3 -m sme_context --data "$HOME/.sme-context" search "customer data residency"
python3 -m sme_context --data "$HOME/.sme-context" bundle "Explain our customer data services" --output context.md
python3 -m sme_context --data "$HOME/.sme-context" serve --port 8765
```

Open `http://127.0.0.1:8765` for processing controls, search, context export, graph and catalogue health. The [Processing screen](PROCESSING_UI.md) queues folder scans and supports pause, resume, cancel, progress and errors. Graph curation remains available through the CLI. Each process reopens the same persistent SQLite file; stopping the interface does not discard the graph. The UI displays at most 500 entities and 100 documents per default request; the API/CLI supports document pagination.

The context export is Markdown; the command also returns a JSON citation manifest. An existing output file is not overwritten. The library assembles evidence without composing an executive narrative. Supply the selected bundle to your chosen authoring agent when you want prose or slides.

## What is extracted

| Format | Text and locators | Limits that remain visible |
|---|---|---|
| `.pptx` | Slides in presentation order, slide text, table text and speaker notes; slide/notes locators | Visual layout, images, charts, diagrams and embedded objects are not interpreted |
| `.docx` | Paragraphs in document order, including paragraphs in table cells | Paragraph locators, not invented page numbers; table geometry, tracked revisions, headers and footnotes are not reconstructed |
| `.xlsx` | Sheet names, row/cell coordinates, shared/inline strings, formulas and cached values | No formula recalculation; dates/number formats remain raw; chart/image meaning is not inferred |
| `.pdf` | Text with page numbers, using installed Poppler or optional pypdf | Scans and complex layouts may need OCR or visual inspection; no OCR is currently performed |
| `.md`, `.txt` | Text with line locators | UTF-8 text; text layout only |
| Legacy `.ppt`, `.doc`, `.xls` | Recorded as unsupported | Convert to `.pptx`, `.docx` or `.xlsx` first; no silent successful import |

Each source has SHA-256, a stable catalogue entry, an active content revision, extraction warnings and status. Every passage carries its source locator and a stable UUID. Images are not automatically promoted to evidence. Empty extraction is recorded as `needs_ocr`; corrupt or encrypted documents appear as errors. Text-only coverage is explicit even when some text was successfully extracted.

Use `files --status error`, `files --status needs_ocr`, `files --status unsupported` or `files --status skipped_large` to find gaps. The default per-source input limit is 1,024 MiB; raise `--max-file-mb` deliberately for exceptional files. OOXML parts and expanded package size have additional extraction limits. PDF conversion has a five-minute timeout. These are resource guardrails, not a hard per-process RAM sandbox.

## Incremental operation and recovery

Run the same ingestion command to refresh a collection. Size/mtime detect unchanged candidates; SHA-256 identifies content changes and byte-identical copies. `--verify-hashes` rechecks bytes even if timestamps were preserved. Chunk-size/overlap/extractor configuration changes create new revisions. Exact duplicate files reuse extracted chunks while retaining separate source paths. This is byte-level deduplication, not semantic near-duplicate detection.

One file is extracted at a time. Chunks are committed in bounded batches to a staging revision, then activated only after successful extraction. A failed replacement is quarantined from current retrieval; it cannot leave half a new document searchable. Completed files survive a crash. Rerunning ingestion retries failed/staging work and skips unchanged completed sources. Files changing during extraction are rejected for a later retry.

Missing files are retired only when you add `--prune`, after a complete directory enumeration. A missing root, an enumeration error or a changed root device prevents unsafe missing-file pruning. “Retired” affects the index, not the original file. Old text revisions and sourced assertions remain available in the database for audit; the current search excludes them. There is no automatic historical-data purge in this release, so retained revisions consume storage over time.

```sh
python3 -m sme_context ingest "/Volumes/Knowledge/Work" --prune
python3 -m sme_context ingest "/Volumes/Knowledge/Work" --verify-hashes
python3 -m sme_context ingest "/Volumes/Knowledge/Work" --watch-seconds 60
```

The last command repeats scans in that terminal until Ctrl-C. It does not install a background service. One writer is allowed at a time; the OS releases its lock after a crash. Readers can use the last committed state. In watch mode the writer lock is held for the process lifetime, so stop the watcher before curation, vector indexing or backup.

“Current” means each source's last committed successful ingestion. A scan can be partial; the library is not one atomic snapshot. A source deletion or edit is not reflected until a refresh scan; this is not a live permission system.

## Build the SME context graph

The source topology is persistent: collections → documents → immutable content revisions → passages. Add a controlled glossary of business entities, services, systems, teams, capabilities, policies and topics. Alias matching records mentions; it does not invent business relationships.

```sh
python3 -m sme_context glossary knowledge/glossary.example.json
python3 -m sme_context entity "Customer Data Services" --kind service --alias CDS
python3 -m sme_context entity "Customer Identifiers" --kind capability
python3 -m sme_context search "Customer Data Services"
```

Replace the example glossary with your own entries. The glossary command accepts a JSON array containing `kind`, `label`, `aliases` and `notes`. Import before ingestion for immediate mention linking, or after ingestion to match existing text. Uncorroborated notes are metadata, not automatically cited facts.

Create a relationship only with a specific current evidence-passage UUID from search:

```sh
python3 -m sme_context assert "Customer Data Services" provides \
  --object "Customer Identifiers" --evidence PASSAGE_UUID
python3 -m sme_context review ASSERTION_UUID --status verified --reviewer "Paul"
python3 -m sme_context graph "Customer Data Services" --hops 2
python3 -m sme_context review ASSERTION_UUID --status withdrawn --reviewer "Paul"
```

Use `--literal` instead of `--object` for an attributed value or proposition. Assertions start as `proposed`. Verification requires an explicit reviewer; withdrawal removes an assertion from normal graph/context retrieval while preserving its review history. “Verified” records a curator's judgement, not independent proof that the proposition is true.

Assertions can have `--valid-from YYYY-MM-DD` and `--valid-to YYYY-MM-DD` with an exclusive end date. `graph --as-of` filters assertion effective dates while still requiring current-source evidence. It is not a historical snapshot of the whole document library. Entity labels shared by different kinds require UUIDs to avoid ambiguous resolution.

Source ownership/authority can be recorded separately:

```sh
python3 -m sme_context files
python3 -m sme_context source DOCUMENT_ID --owner "Service owner" \
  --as-of 2026-12-03 --authority approved
```

Labels are `unreviewed`, `working`, `approved`, `reference` and `superseded`. They apply to the exact source hash. Changed bytes do not inherit the previous version's approval. A superseded source alias is excluded from normal retrieval; another current alias of the same bytes can remain available. This annotation does not mark all claims inside a document as true.

## Context retrieval for the communications agents

The default retrieval is SQLite FTS5 keyword search ranked with BM25. It accepts ordinary words rather than executing caller-supplied FTS/SQL syntax. Scope by collection with `--root ROOT_UUID`; get UUIDs from `status`.

A context bundle contains selected passages, locators, hashes, authority/as-of labels, citation IDs and relevant reviewed graph assertions when their source evidence also fits the budget. Adjacent passages are included within the budget. A scoped bundle does not pull assertion evidence from another collection. A bundle has a character budget, not a claim of exhaustive coverage or an exact model-token count.

Use [the agent integration contract](../knowledge/AGENT_GUIDE.md). The Evidence Analyst must still check the cited text and its limitations. Search hits, entity mentions and reviewed assertions are different evidence types. The local-only store does not automatically send the corpus or bundles to any cloud agent.

## Backup, restore and moving to the other Mac

Use the backup command rather than copying a live SQLite file and ignoring its WAL. Backup uses SQLite's online backup API, verifies database integrity and writes a checksum manifest.

```sh
python3 -m sme_context --data "$HOME/.sme-context" backup "/Volumes/Backups/sme-2026-12-03"
python3 -m sme_context --data "$HOME/.sme-context-restored" restore "/Volumes/Backups/sme-2026-12-03"
python3 -m sme_context --data "$HOME/.sme-context-restored" status
```

The backup includes catalogue, extracted text, FTS index, graph, source metadata, assertions, review history and processing jobs/events. It excludes original source documents, downloaded models and Qdrant's derived index. Restore requires a new/empty destination and verifies the checksum/schema. It restores keyword search and the graph immediately; optional semantic indexing is rebuilt. Keep a separate backup of the originals.

If a collection's path changes on the Mac Pro, use its existing root UUID to preserve identity:

```sh
python3 -m sme_context --data "$HOME/.sme-context-restored" root-move ROOT_UUID "/Volumes/NewSSD/Work"
python3 -m sme_context --data "$HOME/.sme-context-restored" ingest "/Volumes/NewSSD/Work"
```

Moving a root makes its documents pending until their hashes are validated. Unchanged content reuses passage IDs and exact-hash source annotations. Use a private local directory and the Mac's normal disk protection for confidential data; application-level encryption is not implemented.

## Apple Silicon and optional models

Native arm64 Python, SQLite and Poppler benefit from the Mac's CPU/SSD for the model-free core. This release does not implement a Metal kernel for database search, and ingestion is deliberately single-writer/one-file-at-a-time. GPU acceleration is available for the optional model workload. Read [APPLE_SILICON.md](APPLE_SILICON.md) before enabling it.

## Capacity and acceptance

50 GB of files is not 50 GB of text or a known number of chunks. Measure a representative sample containing real slide decks, workbooks, long PDFs and scanned documents. Inspect failed/empty extraction, verify critical tables/notes, test known questions and then expand in stages.

The important sizing measures are source bytes, current/retained chunk counts, extracted database size, revision growth, backup size, initial ingestion duration, unchanged-refresh duration and search latency. The status command reports the first group; the benchmark script supplies a reproducible small synthetic smoke test. No throughput or p95 target for the 50 GB corpus has been established.

Optional 768-dimensional float32 vectors alone need `N × 768 × 4` bytes: about 3.07 GB per million passages, before ANN indexes, payloads and operational overhead. SQLite text/FTS, historical versions, source files and backups need separate space. Use sample measurements rather than treating that formula as a complete hardware recommendation.

See [validation results](VALIDATION.md), [architecture](ARCHITECTURE.md) and the included `benchmark-smoke.json` for measured limits and source references.
