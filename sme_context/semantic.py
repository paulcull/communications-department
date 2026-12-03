"""Explicitly requested local-only semantic retrieval. No cloud SDK or downloads."""
from __future__ import annotations

import hashlib
import json
import math
import urllib.error
import urllib.parse
import urllib.request

from .store import ACTIVE


class LocalHTTP:
    def __init__(self, url, timeout=120):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            raise ValueError("Services must use an HTTP loopback origin, e.g. http://127.0.0.1:11434")
        self.url, self.timeout = url.rstrip("/"), timeout
        # Do not route private library text through an environment-configured proxy.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, path, body=None):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Expected a relative API path")
        request = urllib.request.Request(self.url + path, data=json.dumps(body, allow_nan=False).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json"}, method=method)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            message = exc.read(2048).decode("utf-8", "replace")
            raise RuntimeError(f"Local API {method} {path} returned {exc.code}: {message}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError(f"Local service unavailable at {self.url}: {exc}") from exc


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Local service redirects are not allowed")


class Ollama:
    def __init__(self, url="http://127.0.0.1:11434", model="embeddinggemma", transport=None, require_metal=False):
        self.http = transport or LocalHTTP(url)
        self.model = model
        self.require_metal = require_metal
        self.acceleration = None
        self.validated_models = set()

    def local_model(self, name):
        if ":cloud" in name.lower():
            raise ValueError("Cloud model tags are not allowed")
        if name in self.validated_models:
            return {}
        details = self.http.request("POST", "/api/show", {"model": name})
        if details.get("remote_host") or details.get("remote_model"):
            raise ValueError("Remote-backed Ollama models are not allowed")
        self.validated_models.add(name)
        return details

    def identity(self):
        self.local_model(self.model)
        wanted = self.model if ":" in self.model else self.model + ":latest"
        for model in self.http.request("GET", "/api/tags").get("models", []):
            if model.get("name") in {self.model, wanted}:
                if not model.get("digest"):
                    break
                return {"model": model["name"], "digest": model["digest"]}
        raise RuntimeError(f"Local model {self.model!r} is not installed; pull it explicitly in Ollama first")

    def embed(self, texts):
        self.local_model(self.model)
        result = self.http.request("POST", "/api/embed", {"model": self.model, "input": texts, "truncate": False, "keep_alive": "10m"})
        vectors = result.get("embeddings", [])
        if len(vectors) != len(texts) or not vectors:
            raise RuntimeError("Embedding response has the wrong batch length")
        width = len(vectors[0])
        if not width or any(len(v) != width or any(not isinstance(x, (int, float)) or not math.isfinite(x) for x in v) for v in vectors):
            raise RuntimeError("Embedding vectors are empty, non-finite or inconsistent")
        if self.require_metal and self.acceleration is None:
            from .hardware import offload
            self.acceleration = offload(self, require=True)
        return vectors

    def generate(self, model, prompt):
        self.local_model(model)
        # UTF-8 byte count is a conservative token upper bound for common byte-level
        # tokenizers; reserve room for generation rather than silently losing context.
        if len(prompt.encode("utf-8")) > 28000:
            raise ValueError("Draft prompt too large; reduce the context bundle budget")
        result = self.http.request("POST", "/api/generate", {"model": model, "prompt": prompt, "stream": False,
            "keep_alive": "10m", "options": {"temperature": 0, "num_ctx": 32768}}).get("response", "")
        if self.require_metal:
            from .hardware import offload
            self.acceleration = offload(self, require=True)
        return result


class Qdrant:
    def __init__(self, url="http://127.0.0.1:6333", transport=None):
        self.http = transport or LocalHTTP(url)

    @staticmethod
    def path(collection):
        return "/collections/" + urllib.parse.quote(collection, safe="")

    def ensure(self, collection, width):
        available = self.http.request("GET", "/collections")
        names = {c["name"] for c in available.get("result", {}).get("collections", [])}
        if collection not in names:
            self.http.request("PUT", self.path(collection), {"vectors": {"size": width, "distance": "Cosine", "on_disk": True},
                "on_disk_payload": True, "hnsw_config": {"on_disk": True}})
            return False
        current = self.http.request("GET", self.path(collection))["result"]["config"]["params"]["vectors"]
        if current.get("size") != width or current.get("distance") != "Cosine":
            raise RuntimeError("Qdrant collection schema does not match the local embedding model")
        return True

    def upsert(self, collection, rows, vectors):
        self.http.request("PUT", self.path(collection) + "/points?wait=true", {"points": [
            {"id": row["id"], "vector": vector, "payload": {"chunk_id": row["id"]}} for row, vector in zip(rows, vectors)]})

    def delete(self, collection, ids):
        if ids:
            self.http.request("POST", self.path(collection) + "/points/delete?wait=true", {"points": ids})

    def query(self, collection, vector, limit):
        result = self.http.request("POST", self.path(collection) + "/points/query", {"query": vector, "limit": limit, "with_payload": True})
        return result.get("result", {}).get("points", [])


def sync_vectors(store, ollama, qdrant, *, batch_size=16, limit=None, new_model=False):
    if not 1 <= batch_size <= 128 or (limit is not None and limit < 1):
        raise ValueError("Invalid embedding batch size or limit")
    identity = ollama.identity()
    previous = store.get_meta("vector_config")
    if previous and previous["identity"] != identity and not new_model:
        raise ValueError("Embedding model changed; use --new-model to create a separate index")
    sample = store.db.execute("SELECT c.text FROM chunks c WHERE " + ACTIVE + " LIMIT 1").fetchone()
    if not sample:
        return {"indexed": 0, "failed": 0, "message": "No current text passages to embed"}
    width = len(ollama.embed([sample[0]])[0])
    collection = "sme_" + hashlib.sha256((store.get_meta("store_id") + json.dumps(identity, sort_keys=True)).encode()).hexdigest()[:24]
    existed = qdrant.ensure(collection, width)
    if not existed:
        store.db.execute("DELETE FROM vector_state WHERE collection=?", (collection,))
    config = {"identity": identity, "collection": collection, "dimensions": width}
    store.set_meta("vector_config", config)
    store.db.commit()
    report = {"indexed": 0, "failed": 0, "retired": 0, "collection": collection, "errors": []}
    # Remove derived points that no longer have any current source alias.
    while True:
        retired = [r[0] for r in store.db.execute("SELECT v.chunk_id FROM vector_state v JOIN chunks c ON c.id=v.chunk_id WHERE v.collection=? AND NOT " + ACTIVE + " LIMIT 128", (collection,))]
        if not retired:
            break
        qdrant.delete(collection, retired)
        store.db.executemany("DELETE FROM vector_state WHERE collection=? AND chunk_id=?", [(collection, x) for x in retired])
        store.db.commit()
        report["retired"] += len(retired)
    cursor = ""
    while limit is None or report["indexed"] + report["failed"] < limit:
        count = batch_size if limit is None else min(batch_size, limit - report["indexed"] - report["failed"])
        rows = list(store.db.execute("SELECT c.id,c.text FROM chunks c WHERE c.id>? AND " + ACTIVE + " AND NOT EXISTS (SELECT 1 FROM vector_state v WHERE v.chunk_id=c.id AND v.collection=? AND v.state='ready') ORDER BY c.id LIMIT ?", (cursor, collection, count)))
        if not rows:
            break
        cursor = rows[-1]["id"]
        try:
            vectors = ollama.embed([r["text"] for r in rows])
            if any(len(v) != width for v in vectors):
                raise RuntimeError("Embedding dimensions changed during indexing")
            qdrant.upsert(collection, rows, vectors)
            for row in rows:
                store.db.execute("INSERT INTO vector_state VALUES (?,?,'ready',NULL) ON CONFLICT(chunk_id,collection) DO UPDATE SET state='ready',error=NULL", (row["id"], collection))
            report["indexed"] += len(rows)
        except Exception as exc:
            for row in rows:
                store.db.execute("INSERT INTO vector_state VALUES (?,?,'error',?) ON CONFLICT(chunk_id,collection) DO UPDATE SET state='error',error=excluded.error", (row["id"], collection, str(exc)[:2000]))
            report["failed"] += len(rows)
            report["errors"].append(str(exc)[:500])
        store.db.commit()
    report["acceleration"] = ollama.acceleration or {"verified": False, "note": "Use --require-metal to enforce observed Apple GPU offload."}
    return report


def hybrid_search(store, query, ollama, qdrant, *, limit=10, root=None):
    if not 1 <= limit <= 100:
        raise ValueError("Search limit must be 1–100")
    config = store.get_meta("vector_config")
    if not config:
        raise ValueError("Run vector-sync first, or use keyword search")
    if ollama.identity() != config["identity"]:
        raise ValueError("Query embedding model differs from the indexed model")
    vector = ollama.embed([query])[0]
    if len(vector) != config["dimensions"]:
        raise ValueError("Query embedding dimensions do not match the index")
    candidates = min(1000, max(100, limit * 10))
    lexical = store.search(query, min(100, candidates), root)
    semantic = []
    for hit in qdrant.query(config["collection"], vector, candidates):
        passage = store.passage(str(hit["id"]), root)
        if passage:
            semantic.append(passage)
    # Reciprocal rank fusion; no incompatible BM25/cosine score arithmetic.
    scores, passages = {}, {}
    for ranked in (lexical, semantic):
        for rank, passage in enumerate(ranked, 1):
            key = passage["id"]
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
            passages[key] = passage
    return [passages[key] | {"score": scores[key], "retrieval": "hybrid_rrf"}
            for key in sorted(scores, key=lambda k: (-scores[k], k))[:limit]]
