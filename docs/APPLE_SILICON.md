# Apple Silicon operation

The default SME store needs no model service. Keep that mode if you want local indexing, keyword search, a persistent graph and context exports only. This document describes the optional Metal-accelerated path.

## Native placement

Run Python and Ollama natively on macOS arm64. Run optional Qdrant in Docker with its storage bound to a persistent local SSD directory. Keep Ollama outside the Linux container so it can use Apple's Metal API. The application's graph remains in SQLite on the host; Qdrant is a derived semantic index, not the authoritative graph.

`python3 -m sme_context doctor` reports platform, architecture, Rosetta status when detectable, physical memory when accessible and a recommended embedding batch size. These batch heuristics are 8 for <=16 GiB/unknown RAM, 16 for <=32 GiB, 32 for <96 GiB and 64 above that. They are conservative starting choices, not benchmark-derived optimal settings. Override `--batch-size` after measuring memory and throughput on the actual Mac Pro.

## Start only if you want semantic retrieval

Install the native macOS Ollama distribution and explicitly download your selected local models. The application does not download models. `embeddinggemma` is the configured embedding example; you can choose another installed model. Changing its digest requires an explicit new index.

```sh
ollama pull embeddinggemma
sh scripts/start_ollama_macos.sh
```

The launcher runs a foreground local Ollama server with `OLLAMA_NO_CLOUD=1`, loopback binding, one inference request in parallel and up to two loaded models. If the Ollama app already serves port 11434, quit that instance before using this launcher, or configure equivalent offline settings in that instance. Do not start competing servers. Model download needs network access during setup; inference can then operate locally.

In another terminal, start the optional on-disk vector service:

```sh
docker compose up -d qdrant
python3 -m sme_context vector-sync --require-metal
python3 -m sme_context doctor --services
python3 -m sme_context search "where is the customer information permitted to reside" \
  --mode hybrid --require-metal
```

Set `SME_VECTOR_DIR` to another persistent local SSD directory before starting Compose if desired. The supplied image is pinned to `qdrant/qdrant:v1.20.2`; `QDRANT_IMAGE` can override it after a deliberate compatibility check. Only port 6333 is exposed, bound to 127.0.0.1. Telemetry is disabled in the Compose configuration. Persist the bind-mounted directory when restarting the container.

The embedding client batches inputs, keeps the model warm for ten minutes and rejects silent input truncation. Qdrant persists vectors, ANN graph and payload on disk. A SQLite checkpoint records completed vector batches. Failed batches are retryable; point IDs are stable and upserts are idempotent. Current-source filtering is reapplied against SQLite when retrieving results, and a later sync removes retired points from the current collection.

Hybrid retrieval merges keyword and semantic rankings with reciprocal rank fusion. A query/source collection filter is enforced by the authoritative store. Semantic candidates are capped at 1,000 and filtered after ANN retrieval; a very narrow collection or many stale points can reduce semantic recall. Run sync after source changes; use a focused collection and evaluate real questions rather than assuming perfect recall.

## Verify acceleration rather than infer it from the machine name

After a model is loaded, the application inspects Ollama's `/api/ps` response. `--require-metal` requires native Apple Silicon and a positive reported GPU allocation for the selected embedding model. It fails if the model is unloaded, CPU-only or the interpreter is not native arm64. The check indicates GPU offload on that native platform; it does not prove all operations are on the GPU or establish a throughput figure.

`doctor --services` inspects local identity and GPU allocation without starting an inference or downloading a model. Check `ollama ps` as well when diagnosing partial offload or memory pressure. On Intel or non-Mac systems, omit `--require-metal` and use the locally supported runtime; the model-free core is unchanged.

For optional drafting, install a suitable local chat model of your choice, then:

```sh
python3 -m sme_context ask "What is the current evidence and its limitations?" \
  --chat-model YOUR_INSTALLED_LOCAL_MODEL --mode hybrid --require-metal
```

The chat call also checks offload when required. It requests a 32,768-token context and rejects overly large prompts by a conservative byte-size check. This is not a general model-specific tokenizer or a complete context-window guarantee; use a model supporting the requested window, and reduce bundle size for its memory budget. A smaller quantised model may leave more memory for the index and the operating system. No model size or performance recommendation has been validated on your Mac Pro.

Application requests accept loopback HTTP origins only, ignore environment proxies, reject redirects and reject cloud/remote-backed model declarations. Ollama's own offline configuration remains necessary because the application cannot attest an external server's complete behaviour. No optional model command is invoked by ordinary ingestion, keyword search, graph use, backup, restore or context export.

## Validation boundary

Core tests run locally, including a no-network/no-model test. The optional REST protocols, retries, model drift and offload gate were exercised using deterministic test peers. This environment denied access to the actual Docker socket and Ollama loopback service. Therefore real Qdrant integration, actual Metal offload, embedding quality and Mac Pro throughput remain to be verified on your machine. The included commands are the acceptance steps, not a claim that these checks already passed there.

Primary references, accessed 3 December 2026:

- [Ollama GPU support](https://docs.ollama.com/gpu)
- [Ollama FAQ, including local-only configuration](https://docs.ollama.com/faq)
- [Ollama embedding API](https://docs.ollama.com/api/embed)
- [Ollama running models API](https://docs.ollama.com/api/ps)
- [Qdrant local quickstart](https://qdrant.tech/documentation/quickstart/)
- [Qdrant storage](https://qdrant.tech/documentation/manage-data/storage/)
