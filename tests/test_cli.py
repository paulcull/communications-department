import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CLITests(unittest.TestCase):
    def test_cross_process_ingest_graph_export_backup_restore_without_models(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            sources = base / "sources"
            sources.mkdir()
            (sources / "service.md").write_text("Customer Data Services provides customer identifiers. Its pilot remains unapproved.")
            state = base / "state"
            def cli(*args, data=state, ok=True):
                result = subprocess.run([sys.executable, "-m", "sme_context", "--data", str(data), *args], cwd=project, capture_output=True, text=True, timeout=15)
                if ok:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return json.loads(result.stdout)
                self.assertNotEqual(result.returncode, 0)
                return result
            cli("init")
            report = cli("ingest", str(sources))
            self.assertEqual(report["indexed"], 1)
            hits = cli("search", "identifiers")
            cli("entity", "Customer Data Services", "--kind", "service")
            claim = cli("assert", "Customer Data Services", "provides", "--literal", "Customer identifiers", "--evidence", hits[0]["id"])
            cli("review", claim["assertion_id"], "--status", "verified", "--reviewer", "Synthetic reviewer")
            self.assertEqual(len(cli("graph", "Customer Data Services")["assertions"]), 1)
            export = base / "selected-context.md"
            cli("bundle", "identifiers", "--output", str(export))
            self.assertIn("pilot remains unapproved", export.read_text())
            cli("bundle", "identifiers", "--output", str(export), ok=False)
            backup = base / "backup"
            cli("backup", str(backup))
            recovered = base / "recovered"
            cli("restore", str(backup), data=recovered)
            self.assertEqual(cli("search", "identifiers", data=recovered)[0]["id"], hits[0]["id"])
            self.assertEqual(len(cli("graph", "Customer Data Services", data=recovered)["assertions"]), 1)
            self.assertEqual(cli("ingest", str(sources))["unchanged"], 1)


if __name__ == "__main__":
    unittest.main()
