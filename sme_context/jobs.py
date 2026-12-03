"""Durable local processing queue. One subprocess owns the ingestion writer lock."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from .store import Store, now, writer_lock

TERMINAL = {"completed", "completed_with_errors", "failed", "cancelled", "paused", "interrupted"}


def list_jobs(store, limit=100):
    result = []
    for row in store.db.execute("SELECT * FROM processing_jobs ORDER BY created_at DESC LIMIT ?", (min(100, max(1, limit)),)):
        record = dict(row)
        record["report"] = json.loads(record["report"]) if record["report"] else None
        result.append(record)
    return result


def events(store, job_id, after=0):
    if after == 0:
        rows = store.db.execute("SELECT * FROM (SELECT * FROM job_events WHERE job_id=? ORDER BY id DESC LIMIT 100) ORDER BY id", (job_id,))
        return [dict(r) | {"event": json.loads(r["event"])} for r in rows]
    return [dict(r) | {"event": json.loads(r["event"])} for r in store.db.execute(
        "SELECT * FROM job_events WHERE job_id=? AND id>? ORDER BY id LIMIT 100", (job_id, after))]


class JobManager:
    def __init__(self, directory, *, start=True):
        self.directory = Path(directory).expanduser().resolve()
        self.guard = writer_lock(self.directory / ".ui-manager")
        self.guard.__enter__()
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.active = None
        self.process = None
        self.thread = None
        with Store(self.directory) as store:
            store.db.execute("UPDATE processing_jobs SET status='interrupted',pid=NULL,updated_at=?,error='UI process stopped before this job was finalised; resume to retry committed work' WHERE status IN ('running','pausing','cancelling')", (now(),))
            store.db.commit()
        if start:
            self.thread = threading.Thread(target=self._loop, daemon=True, name="sme-processing-queue")
            self.thread.start()

    def create(self, directory, label=None, prune=False, verify_hashes=False):
        path = Path(directory).expanduser().resolve()
        if not path.is_dir() or path == self.directory or path.is_relative_to(self.directory):
            raise ValueError("Choose an accessible source folder outside the store directory")
        if not isinstance(prune, bool) or not isinstance(verify_hashes, bool):
            raise ValueError("prune and verify_hashes must be booleans")
        if label is not None and (not isinstance(label, str) or len(label) > 200):
            raise ValueError("Collection label must be text of at most 200 characters")
        identifier = str(uuid.uuid4())
        with self.lock, Store(self.directory) as store:
            store.db.execute("INSERT INTO processing_jobs(id,directory,label,prune,verify_hashes,status,created_at,updated_at) VALUES (?,?,?,?,?,'queued',?,?)",
                             (identifier, str(path), label, int(prune), int(verify_hashes), now(), now()))
            store.db.commit()
        return {"job_id": identifier, "status": "queued"}

    def control(self, job_id, action):
        with self.lock, Store(self.directory) as store:
            row = store.db.execute("SELECT status FROM processing_jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                raise ValueError("Unknown processing job")
            status = row[0]
            if action == "resume" and status in {"paused", "interrupted", "failed", "completed_with_errors"}:
                state = "queued"
            elif action == "pause" and status in {"queued", "running"}:
                state = "pausing" if status == "running" else "paused"
            elif action == "cancel" and status in {"queued", "running", "paused", "interrupted", "failed", "completed_with_errors"}:
                state = "cancelling" if status == "running" else "cancelled"
            else:
                raise ValueError(f"Cannot {action} a {status} job")
            store.db.execute("UPDATE processing_jobs SET status=?,updated_at=? WHERE id=?", (state, now(), job_id))
            store.db.commit()
            if state in {"pausing", "cancelling"} and self.active == job_id and self.process:
                self._terminate(self.process)
            return {"job_id": job_id, "status": state}

    @staticmethod
    def _terminate(process):
        if process.poll() is not None:
            return
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        except ProcessLookupError:
            pass

    def _loop(self):
        while not self.stop.is_set():
            try:
                if not self.run_next():
                    self.stop.wait(.3)
            except Exception as exc:
                # Keep the queue visible; record failure rather than silently lose it.
                if self.active:
                    with Store(self.directory) as store:
                        store.db.execute("UPDATE processing_jobs SET status='failed',error=?,updated_at=?,pid=NULL WHERE id=?", (str(exc)[:2000], now(), self.active))
                        store.db.commit()
                with self.lock:
                    if self.process:
                        self._terminate(self.process)
                    self.active, self.process = None, None
                self.stop.wait(.3)

    def run_next(self):
        with self.lock, Store(self.directory) as store:
            if self.stop.is_set():
                return False
            job = store.db.execute("SELECT * FROM processing_jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not job:
                return False
            identifier = job["id"]
            self.active = identifier
            store.db.execute("UPDATE processing_jobs SET status='running',started_at=?,updated_at=?,processed=0,error=NULL,report=NULL WHERE id=?", (now(), now(), identifier))
            store.db.commit()
            reports = self.directory / "job-reports"
            reports.mkdir(exist_ok=True, mode=0o700)
            report_path = reports / (identifier + ".json")
            command = [sys.executable, "-m", "sme_context.job_worker", "--data", str(self.directory), "ingest", job["directory"]]
            if job["label"]:
                command += ["--label", job["label"]]
            if job["prune"]:
                command += ["--prune"]
            if job["verify_hashes"]:
                command += ["--verify-hashes"]
            environment = os.environ.copy()
            environment["SME_JOB_PARENT_PID"] = str(os.getpid())
            output = report_path.open("w", encoding="utf-8")
            try:
                process = subprocess.Popen(command, stdout=output, stderr=subprocess.PIPE, text=True,
                    env=environment, start_new_session=os.name == "posix")
            except Exception:
                output.close()
                raise
            self.process = process
            store.db.execute("UPDATE processing_jobs SET pid=? WHERE id=?", (process.pid, identifier))
            store.db.commit()
        last_error = None
        try:
            for line in process.stderr:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    event = {"status": "message", "message": line.strip()[:2000]}
                    last_error = event["message"]
                completed = event.get("status") in {"ready", "needs_ocr", "error", "unchanged", "unsupported", "skipped_large"}
                with Store(self.directory) as store:
                    store.db.execute("INSERT INTO job_events(job_id,created_at,event) VALUES (?,?,?)", (identifier, now(), json.dumps(event)))
                    store.db.execute("UPDATE processing_jobs SET processed=processed+?,last_path=coalesce(?,last_path),updated_at=? WHERE id=?", (int(completed), event.get("path"), now(), identifier))
                    store.db.commit()
            result_code = process.wait()
        finally:
            output.close()
            if process.stderr:
                process.stderr.close()
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            report = None
        with self.lock, Store(self.directory) as store:
            current = store.db.execute("SELECT status FROM processing_jobs WHERE id=?", (identifier,)).fetchone()[0]
            state = "paused" if current == "pausing" else "cancelled" if current == "cancelling" else (
                "completed" if result_code == 0 else "completed_with_errors" if report else "failed")
            store.db.execute("UPDATE processing_jobs SET status=?,finished_at=?,updated_at=?,pid=NULL,report=?,error=? WHERE id=?",
                (state, now(), now(), json.dumps(report) if report else None, last_error if state == "failed" else None, identifier))
            store.db.commit()
            self.active, self.process = None, None
        return True

    def close(self):
        self.stop.set()
        with self.lock:
            if self.active and self.process:
                with Store(self.directory) as store:
                    store.db.execute("UPDATE processing_jobs SET status='pausing',updated_at=? WHERE id=? AND status='running'", (now(), self.active))
                    store.db.commit()
                self._terminate(self.process)
        if self.thread:
            self.thread.join(timeout=10)
            if self.thread.is_alive() and self.process:
                if os.name == "posix":
                    try:
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    self.process.kill()
                self.thread.join(timeout=3)
        self.guard.__exit__(None, None, None)
