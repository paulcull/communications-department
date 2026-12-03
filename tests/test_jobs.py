import tempfile
import time
import unittest
from pathlib import Path

from sme_context.jobs import JobManager, events, list_jobs
from sme_context.store import Store, now


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.sources = self.base / "sources"
        self.sources.mkdir()
        (self.sources / "one.md").write_text("Shared Service has an unapproved proposal.")
        self.data = self.base / "state"
        self.manager = JobManager(self.data, start=False)

    def tearDown(self):
        self.manager.close()
        self.temp.cleanup()

    def jobs(self):
        with Store(self.data) as store:
            return list_jobs(store)

    def test_queued_pause_restart_resume_and_actual_worker(self):
        job = self.manager.create(self.sources, "Sample")
        self.manager.control(job["job_id"], "pause")
        self.assertEqual(self.jobs()[0]["status"], "paused")
        self.manager.close()
        self.manager = JobManager(self.data, start=False)
        self.assertEqual(self.jobs()[0]["status"], "paused")
        self.manager.control(job["job_id"], "resume")
        self.assertTrue(self.manager.run_next())
        result = self.jobs()[0]
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(result["processed"], 1)
        with Store(self.data) as store:
            self.assertIn("unapproved", store.search("proposal")[0]["text"])
            self.assertTrue(events(store, job["job_id"]))

    def test_cancellation_and_invalid_roots(self):
        job = self.manager.create(self.sources)
        self.manager.control(job["job_id"], "cancel")
        self.assertEqual(self.jobs()[0]["status"], "cancelled")
        self.assertFalse(self.manager.run_next())
        with self.assertRaises(ValueError):
            self.manager.create(self.data)
        with self.assertRaises(ValueError):
            self.manager.create(self.base / "missing")

    def test_extraction_errors_are_a_completed_job_with_errors(self):
        (self.sources / "bad.docx").write_text("Corrupt ZIP")
        self.manager.create(self.sources)
        self.manager.run_next()
        result = self.jobs()[0]
        self.assertEqual(result["status"], "completed_with_errors")
        self.assertEqual(result["report"]["failed"], 1)
        self.assertEqual(result["processed"], 2)

    def test_interrupted_state_and_single_manager(self):
        job = self.manager.create(self.sources)
        with Store(self.data) as store:
            store.db.execute("UPDATE processing_jobs SET status='running' WHERE id=?", (job["job_id"],))
            store.db.commit()
        with self.assertRaises(RuntimeError):
            JobManager(self.data, start=False)
        self.manager.close()
        self.manager = JobManager(self.data, start=False)
        self.assertEqual(self.jobs()[0]["status"], "interrupted")

    def test_real_running_pause_and_resume_keeps_completed_work(self):
        for i in range(500):
            (self.sources / f"file-{i}.md").write_text(f"Service record{i} supports evidence.")
        self.manager.close()
        self.manager = JobManager(self.data)
        identifier = self.manager.create(self.sources)["job_id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            row = self.jobs()[0]
            if row["status"] == "running" and row["processed"] >= 3:
                break
            time.sleep(.01)
        self.manager.control(identifier, "pause")
        while time.monotonic() < deadline and self.jobs()[0]["status"] != "paused":
            time.sleep(.01)
        self.assertEqual(self.jobs()[0]["status"], "paused")
        self.manager.control(identifier, "resume")
        while time.monotonic() < deadline and self.jobs()[0]["status"] not in {"completed", "failed"}:
            time.sleep(.02)
        result = self.jobs()[0]
        self.assertEqual(result["status"], "completed", result)
        self.assertGreater(result["report"]["unchanged"], 0)


if __name__ == "__main__":
    unittest.main()
