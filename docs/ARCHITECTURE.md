# SME context architecture

The system has a model-free core and optional local semantic services. SQLite is authoritative for the catalogue, extracted evidence, graph and curation history. All persistence paths are local and configurable. Source files are read in place.

```mermaid
flowchart TB
  Sources["Office files and PDFs"] --> Ingest["Incremental extractor"]
  Ingest --> SQLite["SQLite: catalogue, text and graph"]
  SQLite --> Keyword["FTS5 keyword retrieval"]
  SQLite -. "explicit vector sync" .-> Embed["Native Ollama: optional embeddings"]
  Embed --> Vectors["Local Qdrant: derived index"]
  Query["Scoped question"] --> Keyword
  Query -. "optional hybrid mode" .-> Vectors
  Keyword --> Validate["Current-source and scope checks"]
  Vectors --> Validate
  SQLite --> Validate
  Validate --> Bundle["Cited context bundle"]
  Bundle -. "selected authoring input" .-> Comms["Communications roles"]
```

The default path is Sources → SQLite → keyword retrieval → context. It invokes no model and makes no outbound requests. The UI is a loopback interface for search and a durable ingestion queue. It uses no CDN, external font, analytics or hosted UI service.

## Storage model

| Table | Purpose and identity |
|---|---|
| `roots` | Collection UUID, local source directory, label and last accepted filesystem device |
| `documents` | One physical source path within a root; fingerprint, active revision, status and extraction warnings |
| `revisions` | Content SHA plus extractor/chunk configuration; immutable text version once ready; duplicates share it |
| `chunks` | Stable UUID, source locator and extracted text within a revision |
| `chunk_fts` | SQLite FTS5 external-content index over chunk text |
| `source_meta` | Curator-provided owner/date/authority keyed to document and exact source hash |
| `entities`, `aliases` | Controlled SME vocabulary and labels |
| `mentions` | Deterministic alias-to-passage links, explicitly not factual assertions |
| `assertions` | Typed subject/predicate/object-or-literal with evidence, review state and effective dates |
| `assertion_reviews` | Recorded assertion status transitions and reviewer |
| `processing_jobs`, `job_events` | Durable UI queue, process state, progress and errors |
| `scan_runs` | Scan completion and counters, including partial directory enumeration |
| `vector_state`, `meta` | Optional derived-index checkpoints, embedding identity, collection and schema metadata |

The graph uses indexed adjacency tables and source foreign keys in SQLite. `graph` traverses reviewed, effective edges up to three hops with output bounds. It includes mention links separately. Graph context is persisted, not reconstructed from an in-memory conversation.

Source-date and authority fields are unknown until supplied. File modification time is a refresh fingerprint, not a claim that the document was approved on that date. An authority label belongs to exact bytes; a replacement does not inherit it. Assertion dates constrain the asserted relationship, while current-source checks constrain its evidence. Historic revisions are retained, but full document-library time travel is not implemented.

## Write and recovery model

An OS advisory writer lock serialises ingestion, curation, vector sync, backup and root moves for this application. SQLite WAL allows concurrent readers of committed state. Database operations use foreign keys, full synchronous commits and a bounded cache. New stores use owner-only database file permissions on POSIX systems.

The ingestion unit of recovery is a source revision. Extracted chunks can be committed in batches while their revision is staging; current retrieval requires an active document pointing to successfully indexed text. A failed or interrupted replacement is not silently mixed with old text. Old successful revisions remain retained and the failed source is quarantined until a successful retry.

The scanner visits one source at a time, hashes with streaming I/O and reads Office XML in parts. XLSX shared strings spill to a temporary SQLite table. It avoids loading the corpus or all file paths into RAM. Large individual files still have parser-specific memory costs; limits/timeouts are not a process sandbox. Text-only extraction deliberately exposes coverage gaps.

Pruning retires catalogue entries after a completed scan with no enumeration errors and an unchanged root device. A deliberate root move preserves root/document identity, marks sources pending and requires a rescan. This supports moving the persistent graph to the other Mac while revalidating original-file paths and hashes.

## Retrieval and evidence

Lexical search uses BM25 over quoted tokens, then current-source and optional collection filtering. Duplicate physical copies supply alternate source paths for the same chunk. Returned sources are capped at twenty aliases per passage. Retained history is excluded from results, though its text still contributes to the shared FTS corpus statistics; very large revision histories may warrant a future separate historical index or retention policy.

Optional semantic retrieval uses local embedding batches, an embedding model name/digest, dimension checks and a per-store/per-model Qdrant collection. Qdrant's vectors and HNSW index are on disk. Points contain stable passage IDs; SQLite rechecks currentness and collection scope after ANN retrieval. Reciprocal rank fusion merges ranks. Candidate caps and post-filtering can lower recall for narrow collections; this needs evaluation on the actual corpus.

The semantic index is eventually consistent with ingestion. Interrupted upserts are replayable; committed successful batches are skipped. Model changes require a separate explicit index. Old collections are not automatically deleted. If the current collection is lost, sync recreates it and clears its stale local completion flags. Restoring SQLite clears optional vector state so it can be rebuilt.

Bundles are selections with provenance and a character budget. Reviewed graph claims are included only with their current, in-scope source passage. Adjacent evidence can be added within the budget. The authoring agent must inspect source limitations and conflicts; a search result or a syntactically valid citation does not establish truth or completeness.

## Deployment boundary

This is a single-user local application. Root filters organise context; they are not multi-user access-control enforcement. The web server binds to loopback and rejects foreign Host/Origin requests. Search routes are read-only; processing mutations require a per-session UI token and same-origin checks. Jobs run in isolated subprocesses, retain committed work on pause and persist queue/history in SQLite. Ingestion never executes Office macros or invokes an LLM. Optional API clients accept only loopback origins and do not use environment proxies or follow redirects.

The default path is tested with network calls disabled. Optional Ollama must also be configured to disable cloud features. The application rejects cloud tags and declared remote-backed aliases but cannot attest an independently configured server's complete behaviour. No cloud fallback exists in this application.

SQLite backup captures a consistent logical snapshot with graph and evidence. Original files, models and Qdrant's derived index have separate lifecycle/storage. The original source paths remain recorded in restored evidence; root moves and rescans revalidate them.

## Technical basis

Primary documentation accessed 3 December 2026:

- [SQLite FTS5](https://www.sqlite.org/fts5.html): external-content indexing, BM25 and token query syntax.
- [SQLite WAL](https://www.sqlite.org/wal.html): reader/writer behaviour and local shared-memory requirements.
- [SQLite online backup](https://www.sqlite.org/backup.html): consistent backup of a running database.
- [Microsoft Open XML shared strings](https://learn.microsoft.com/en-us/office/open-xml/spreadsheet/working-with-the-shared-string-table): spreadsheet text representation.
- [pypdf extraction limits](https://pypdf.readthedocs.io/en/stable/user/extract-text.html): image-only pages, memory and layout limitations.
- [Ollama embedding API](https://docs.ollama.com/api/embed): batch embeddings and explicit truncation control.
- [Qdrant collection API](https://api.qdrant.tech/api-reference/collections/create-collection) and [query API](https://api.qdrant.tech/api-reference/search/query-points): persisted vector collection and ANN retrieval protocol.

These choices provide a runnable foundation. Corpus-scale performance, OCR, visual/table interpretation, automatic relationship extraction, multi-user permissions and live service integrations are outside the completed validation described in this release.
