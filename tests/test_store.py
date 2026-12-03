import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sme_context.context import bundle
from sme_context.extract import Unit
from sme_context.ingest import ingest
from sme_context.server import allowed_request, allowed_mutation, dispatch
from sme_context.store import Store, restore, writer_lock


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "sources"
        self.root.mkdir()
        self.data = self.base / "state"
        self.store = Store(self.data)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_persistence_incremental_and_pipeline_change(self):
        self.write("service.md", "Customer Data Services supports customer identifiers.")
        first = ingest(self.store, self.root)
        hit = self.store.search("identifiers")[0]
        again = ingest(self.store, self.root)
        self.assertEqual(again["unchanged"], 1)
        self.assertEqual(again["bytes_hashed"], 0)
        self.store.close()
        self.store = Store(self.data)
        self.assertEqual(self.store.search("identifiers")[0]["id"], hit["id"])
        ingest(self.store, self.root, chunk_size=500)
        self.assertNotEqual(self.store.search("identifiers")[0]["id"], hit["id"])
        self.assertEqual(first["indexed"], 1)

    def test_duplicate_aliases_and_deletion(self):
        one = self.write("one.txt", "A unique identifier supports the customer service.")
        two = self.write("two.txt", one.read_text())
        report = ingest(self.store, self.root)
        self.assertEqual(report["reused"], 1)
        hits = self.store.search("identifier")
        self.assertEqual(len(hits), 1)
        self.assertEqual(len(hits[0]["sources"]), 2)
        one.unlink()
        ingest(self.store, self.root, prune=True)
        self.assertEqual(len(self.store.search("identifier")[0]["sources"]), 1)
        two.unlink()
        ingest(self.store, self.root, prune=True)
        self.assertEqual(self.store.search("identifier"), [])

    def test_changed_source_retires_old_evidence_and_authority(self):
        path = self.write("proposal.txt", "Customer Data Services pilot costs £180000.")
        ingest(self.store, self.root)
        old = self.store.search("180000")[0]
        doc_id = old["sources"][0]["document_id"]
        self.store.annotate_source(doc_id, authority="approved", owner="Fictional owner", as_of="2026-12-03")
        self.store.add_entity("service", "Customer Data Services")
        self.store.assert_fact("Customer Data Services", "estimated_cost", old["id"], literal="£180000", status="verified", reviewer="Synthetic reviewer")
        self.assertEqual(len(self.store.graph("Customer Data Services")["assertions"]), 1)
        path.write_text("Customer Data Services pilot costs £120000 and has changed scope.")
        ingest(self.store, self.root)
        self.assertEqual(self.store.search("180000"), [])
        self.assertEqual(self.store.graph("Customer Data Services")["assertions"], [])
        new = self.store.search("120000")[0]
        self.assertEqual(new["sources"][0]["authority"], "unreviewed")
        self.assertEqual(self.store.status()["retained_revisions"], 2)

    def test_failed_replacement_is_quarantined_and_retry_resumes(self):
        self.write("service.md", "The old customer value is known.")
        ingest(self.store, self.root)
        self.write("service.md", "A changed file with replacement material.")
        def broken(_):
            yield Unit("paragraph 1", "Partial new evidence must not be searchable.")
            raise RuntimeError("Simulated extraction crash")
        with patch("sme_context.ingest.extract.units", broken):
            result = ingest(self.store, self.root)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.store.search("known Partial"), [])
        result = ingest(self.store, self.root)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(len(self.store.search("replacement")), 1)

    def test_enumeration_error_disables_pruning(self):
        self.write("a.md", "Surviving evidence remains accessible.")
        ingest(self.store, self.root)
        def denied(root, onerror, followlinks):
            onerror(PermissionError("Simulated unreadable directory"))
            return iter(())
        with patch("sme_context.ingest.os.walk", denied):
            result = ingest(self.store, self.root, prune=True)
        self.assertTrue(result["scan_errors"])
        self.assertEqual(result["deleted"], 0)
        self.assertTrue(self.store.search("Surviving"))
        with self.assertRaises(ValueError):
            ingest(self.store, self.base / "missing", prune=True)

    def test_graph_mentions_temporal_review_and_ambiguous_names(self):
        self.write("evidence.txt", "Data and Service Alpha have an unverified link. Metadata is a different word.")
        ingest(self.store, self.root)
        data = self.store.add_entity("concept", "Data")
        service = self.store.add_entity("service", "Service Alpha", ["Alpha"])
        evidence = self.store.search("unverified")[0]["id"]
        self.store.assert_fact(data["id"], "supports", evidence, object=service["id"])
        self.assertFalse(self.store.graph(data["id"])["assertions"])
        self.assertTrue(self.store.graph(data["id"])["mentions"])
        self.store.assert_fact(data["id"], "supports", evidence, object=service["id"], status="verified", reviewer="Reviewer", valid_from="2026-01-01", valid_to="2027-01-01")
        self.assertEqual(len(self.store.graph(data["id"], as_of="2026-12-03")["assertions"]), 1)
        self.assertEqual(len(self.store.graph(data["id"], as_of="2027-01-01")["assertions"]), 0)
        self.store.add_entity("team", "Data")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.store.entity("Data")
        with self.assertRaises(ValueError):
            self.store.assert_fact(data["id"], "supports", evidence, literal="x", status="verified")

    def test_backup_restore_and_checksum(self):
        self.write("a.md", "Persistent graph evidence for the Data service.")
        ingest(self.store, self.root)
        entity = self.store.add_entity("service", "Data")
        evidence = self.store.search("Persistent")[0]["id"]
        self.store.assert_fact(entity["id"], "supports", evidence, literal="An attributed proposition", status="verified", reviewer="Reviewer")
        backup = self.base / "backup"
        self.store.backup(backup)
        destination = self.base / "restored"
        restore(backup, destination)
        with Store(destination) as recovered:
            self.assertEqual(recovered.search("Persistent")[0]["id"], evidence)
            self.assertEqual(len(recovered.graph(entity["id"])["assertions"]), 1)
            self.assertEqual(recovered.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaises(ValueError):
            restore(backup, destination)
        with (backup / "context.sqlite3").open("ab") as f:
            f.write(b"damage")
        with self.assertRaisesRegex(ValueError, "checksum"):
            restore(backup, self.base / "badrestore")

    def test_scope_and_bundle_budget_do_not_pull_foreign_graph_evidence(self):
        self.write("a.md", "Shared Service has a local description.")
        a = ingest(self.store, self.root)["root_id"]
        other = self.base / "private-collection"
        other.mkdir()
        (other / "b.md").write_text("Shared Service has a confidential foreign-collection condition.")
        b = ingest(self.store, other)["root_id"]
        self.store.add_entity("service", "Shared Service")
        foreign = self.store.search("confidential", root=b)[0]
        self.store.assert_fact("Shared Service", "has_condition", foreign["id"], literal="Foreign fact", status="verified", reviewer="Reviewer")
        hits = self.store.search("Shared Service", root=a)
        result = bundle(self.store, "Shared Service", hits, root=a, char_budget=2000)
        self.assertLessEqual(len(result["markdown"]), 2000)
        self.assertNotIn("confidential", result["markdown"])
        self.assertNotIn("Foreign fact", result["markdown"])
        self.assertNotIn(str(other), result["markdown"])
        self.assertEqual(result["reviewed_assertions"], [])

    def test_superseded_alias_and_safe_search_and_readonly_api(self):
        self.write("a.md", "Control evidence must be reviewed.")
        ingest(self.store, self.root)
        hit = self.store.search('"Control" OR (evidence)')[0]
        self.assertEqual(dispatch(self.data, "/api/search?q=Control")[0]["id"], hit["id"])
        self.assertFalse(allowed_request("evil.example:8765", None, 8765))
        self.assertFalse(allowed_request("127.0.0.1:8765", "https://evil.example", 8765))
        self.assertTrue(allowed_request("127.0.0.1:8765", "http://127.0.0.1:8765", 8765))
        self.store.annotate_source(hit["sources"][0]["document_id"], authority="superseded")
        self.assertEqual(self.store.search("Control"), [])
        self.assertEqual(self.store.search("🤔"), [])

    def test_writer_lock_released(self):
        with writer_lock(self.data):
            with self.assertRaises(RuntimeError):
                with writer_lock(self.data):
                    pass
        with writer_lock(self.data):
            pass

    def test_withdrawal_removes_fact_and_retains_review_history(self):
        self.write("service.md", "Shared Service has a disputed capability.")
        ingest(self.store, self.root)
        self.store.add_entity("service", "Shared Service")
        evidence = self.store.search("disputed")[0]["id"]
        identifier = self.store.assert_fact("Shared Service", "provides", evidence, literal="Capability")
        self.store.review_assertion(identifier, "verified", "Reviewer A")
        self.assertTrue(self.store.graph("Shared Service")["assertions"])
        self.store.review_assertion(identifier, "withdrawn", "Reviewer B")
        self.assertFalse(self.store.graph("Shared Service")["assertions"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM assertion_reviews").fetchone()[0], 2)

    def test_source_mutation_is_not_published(self):
        path = self.write("changing.txt", "Initial contents.")
        def moving(_):
            yield Unit("line 1", "Initial contents.")
            path.write_text("Different contents written while extraction was running.")
        with patch("sme_context.ingest.extract.units", moving):
            result = ingest(self.store, self.root)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.store.search("Initial Different"), [])
        self.assertEqual(ingest(self.store, self.root)["failed"], 0)

    def test_assertion_and_passage_context_budget(self):
        self.write("service.md", "Shared Service provides a context capability.")
        ingest(self.store, self.root)
        self.store.add_entity("service", "Shared Service")
        hit = self.store.search("Shared Service")[0]
        self.store.assert_fact("Shared Service", "provides", hit["id"], literal="A" * 1900, status="verified", reviewer="Reviewer")
        result = bundle(self.store, "Shared Service", [hit], char_budget=2000)
        self.assertLessEqual(len(result["markdown"]), 2000)

    def test_root_move_revalidates_and_reuses_passages(self):
        self.write("service.md", "Persistent source evidence.")
        root_id = ingest(self.store, self.root)["root_id"]
        original = self.store.search("Persistent")[0]["id"]
        moved = self.base / "new machine path"
        self.root.rename(moved)
        self.store.move_root(root_id, moved)
        self.assertEqual(self.store.search("Persistent"), [])
        result = ingest(self.store, moved)
        self.assertEqual(result["root_id"], root_id)
        self.assertEqual(result["reused"], 1)
        self.assertEqual(self.store.search("Persistent")[0]["id"], original)

    def test_changed_device_does_not_prune_missing_sources(self):
        self.write("a.md", "An indexed document.")
        root_id = ingest(self.store, self.root)["root_id"]
        self.store.db.execute("UPDATE roots SET device=-1 WHERE id=?", (root_id,))
        self.store.db.commit()
        (self.root / "a.md").unlink()
        result = ingest(self.store, self.root, prune=True)
        self.assertEqual(result["deleted"], 0)
        self.assertIn("prune_skipped", result)

    def test_backup_path_with_spaces_and_fragment_character(self):
        self.write("a.md", "Backup path evidence.")
        ingest(self.store, self.root)
        backup = self.base / "snapshot # one"
        self.store.backup(backup)
        restore(backup, self.base / "recovered # one")

    def test_processing_requests_require_same_origin_and_ui_token(self):
        self.assertFalse(allowed_mutation("127.0.0.1:8765", None, None, "token", 8765))
        self.assertFalse(allowed_mutation("127.0.0.1:8765", "https://evil.example", "token", "token", 8765))
        self.assertTrue(allowed_mutation("127.0.0.1:8765", "http://127.0.0.1:8765", "token", "token", 8765))


if __name__ == "__main__":
    unittest.main()
