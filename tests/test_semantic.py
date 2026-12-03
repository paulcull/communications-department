import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sme_context.context import answer, bundle
from sme_context.hardware import offload
from sme_context.ingest import ingest
from sme_context.semantic import LocalHTTP, Ollama, Qdrant, hybrid_search, sync_vectors
from sme_context.store import Store


class FakeServices:
    """Deterministic protocol peer, NOT a real model or Qdrant integration test."""
    def __init__(self):
        self.collection = None
        self.points = {}
        self.fail = False
        self.digest = "model-digest-1"
        self.gpu = 1000
        self.requests = []

    def request(self, method, path, body=None):
        self.requests.append((method, path, body))
        if path == "/api/show":
            return {}
        if path == "/api/tags":
            return {"models": [{"name": "embeddinggemma:latest", "digest": self.digest}]}
        if path == "/api/ps":
            return {"models": [{"name": "embeddinggemma:latest", "size_vram": self.gpu}]}
        if path == "/api/embed":
            if self.fail:
                raise RuntimeError("Injected local embedding failure")
            assert body["truncate"] is False
            return {"embeddings": [[1., 0.] if any(w in text.lower() for w in ["residency", "location", "where"]) else [0., 1.] for text in body["input"]]}
        if path == "/collections":
            return {"result": {"collections": [{"name": self.collection}] if self.collection else []}}
        if method == "PUT" and "/points" not in path:
            self.collection = path.rsplit("/", 1)[-1]
            assert body["vectors"]["on_disk"] is True
            assert body["hnsw_config"]["on_disk"] is True
            self.width = body["vectors"]["size"]
            return {"result": True}
        if method == "GET" and path.startswith("/collections/"):
            return {"result": {"config": {"params": {"vectors": {"size": self.width, "distance": "Cosine"}}}}}
        if "/points?" in path:
            for point in body["points"]:
                self.points[point["id"]] = point
            return {"result": {"status": "completed"}}
        if "/points/delete" in path:
            for identifier in body["points"]:
                self.points.pop(identifier, None)
            return {"result": {"status": "completed"}}
        if path.endswith("/points/query"):
            ranked = sorted(self.points.values(), key=lambda p: -sum(a*b for a, b in zip(p["vector"], body["query"])))
            return {"result": {"points": [{"id": p["id"], "payload": p["payload"]} for p in ranked[:body["limit"]]]}}
        raise AssertionError((method, path, body))


class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "sources"
        self.root.mkdir()
        (self.root / "policy.md").write_text("Residency policy requires processing in an approved location.")
        self.store = Store(self.base / "store")
        ingest(self.store, self.root)
        self.peer = FakeServices()
        self.ollama = Ollama(transport=self.peer)
        self.qdrant = Qdrant(transport=self.peer)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_protocol_index_restart_and_semantic_only_match(self):
        report = sync_vectors(self.store, self.ollama, self.qdrant)
        self.assertEqual(report["indexed"], 1)
        self.assertEqual(sync_vectors(self.store, self.ollama, self.qdrant)["indexed"], 0)
        hits = hybrid_search(self.store, "where", self.ollama, self.qdrant)
        self.assertIn("Residency", hits[0]["text"])
        self.assertEqual(self.store.search("where"), [])

    def test_embedding_failure_is_persisted_and_resumable(self):
        original = self.ollama.embed
        calls = 0
        def fail_batch(texts):
            nonlocal calls
            calls += 1
            if calls > 1:
                raise RuntimeError("Batch temporarily unavailable")
            return original(texts)
        with patch.object(self.ollama, "embed", fail_batch):
            failed = sync_vectors(self.store, self.ollama, self.qdrant)
        self.assertEqual(failed["failed"], 1)
        self.assertEqual(self.store.status()["vectors"]["error"], 1)
        self.assertEqual(sync_vectors(self.store, self.ollama, self.qdrant)["indexed"], 1)

    def test_stale_vector_cannot_supply_retired_evidence(self):
        sync_vectors(self.store, self.ollama, self.qdrant)
        (self.root / "policy.md").unlink()
        ingest(self.store, self.root, prune=True)
        self.assertEqual(hybrid_search(self.store, "where", self.ollama, self.qdrant), [])

    def test_model_drift_requires_explicit_new_index(self):
        sync_vectors(self.store, self.ollama, self.qdrant)
        self.peer.digest = "changed-digest"
        with self.assertRaises(ValueError):
            sync_vectors(self.store, self.ollama, self.qdrant)
        with self.assertRaises(ValueError):
            hybrid_search(self.store, "where", self.ollama, self.qdrant)

    def test_remote_endpoints_and_cloud_tags_are_rejected(self):
        for url in ["https://api.example.com", "http://192.168.0.2:11434", "http://127.0.0.1.evil:11434", "http://user@localhost:11434", "http://localhost:11434/path"]:
            with self.assertRaises(ValueError):
                LocalHTTP(url)
        with self.assertRaises(ValueError):
            self.ollama.local_model("some-model:cloud")
        with patch.object(self.peer, "request", return_value={"remote_host": "https://cloud.example"}):
            with self.assertRaises(ValueError):
                self.ollama.local_model("remote-alias")

    def test_apple_metal_requires_observed_gpu_offload(self):
        with patch("sme_context.hardware.hardware", return_value={"native_apple_silicon": True}):
            self.assertTrue(offload(self.ollama, require=True)["metal_offload_observed"])
            self.peer.gpu = 0
            with self.assertRaises(RuntimeError):
                offload(self.ollama, require=True)
        with patch("sme_context.hardware.hardware", return_value={"native_apple_silicon": False}):
            with self.assertRaises(RuntimeError):
                offload(self.ollama, require=True)

    def test_core_works_with_network_and_models_disabled(self):
        with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("Network forbidden")):
            result = bundle(self.store, "Residency", self.store.search("Residency"))
            self.assertTrue(result["citations"])
            self.assertIn("approved location", result["markdown"])

    def test_draft_citation_gate(self):
        context = bundle(self.store, "Residency", self.store.search("Residency"))
        with patch.object(self.ollama, "generate", return_value="Invented claim [S99]."):
            self.assertEqual(answer(self.ollama, "local-chat", context)["status"], "citation_check_failed")
        with patch.object(self.ollama, "generate", return_value="An attributed statement [S1]."):
            self.assertEqual(answer(self.ollama, "local-chat", context)["status"], "draft_for_source_review")


if __name__ == "__main__":
    unittest.main()
