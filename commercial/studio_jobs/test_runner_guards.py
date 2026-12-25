#!/usr/bin/env python3
"""Guards for isolated studio job recovery, locking, and cancellation."""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path("/agent/repos/TRANSPORTATION")
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from commercial.studio_jobs import runner


class RunnerGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.previous = runner.JOBS_ROOT
        runner.JOBS_ROOT = self.root
        runner._LOCK_FH = None
        self.children: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for child in self.children:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
        if runner._LOCK_FH is not None:
            runner._LOCK_FH.close()
            runner._LOCK_FH = None
        runner.JOBS_ROOT = self.previous
        self.temp.cleanup()

    def _write_state(self, job_id: str, payload: dict) -> None:
        path = self.root / job_id
        path.mkdir(parents=True, exist_ok=True)
        (path / "state.json").write_text(json.dumps(payload) + "\n", encoding="utf-8")

    def _spawn_producer(self, job_id: str | None = None) -> subprocess.Popen:
        script = self.root / "produce_commercial.py"
        script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
        env = os.environ.copy()
        if job_id:
            env["CRYSTAL30_JOB_ID"] = job_id
        child = subprocess.Popen(
            [sys.executable, str(script)],
            start_new_session=True,
            env=env,
        )
        self.children.append(child)
        deadline = time.time() + 2
        while time.time() < deadline and runner.producer_identity(child.pid) is None:
            time.sleep(0.05)
        self.assertIsNotNone(runner.producer_identity(child.pid))
        return child

    def _spawn_unrelated(self) -> subprocess.Popen:
        child = subprocess.Popen(["sleep", "30"], start_new_session=True)
        self.children.append(child)
        return child

    def test_queued_job_without_pid_counts_as_active(self) -> None:
        self._write_state("queued1", {"job_id": "queued1", "status": "queued"})
        self.assertTrue(runner.active_disk_job())

    def test_recovery_does_not_kill_unrelated_reused_pid(self) -> None:
        unrelated = self._spawn_unrelated()
        self._write_state(
            "stale1",
            {
                "job_id": "stale1",
                "status": "running",
                "pid": unrelated.pid,
                "pid_starttime": 1,
            },
        )
        runner.recover_stale_jobs()
        self.assertIsNone(unrelated.poll())
        state = json.loads((self.root / "stale1" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "failed")

    def test_recovery_stops_matching_orphaned_producer(self) -> None:
        producer = self._spawn_producer()
        identity = runner.producer_identity(producer.pid)
        assert identity is not None
        self._write_state(
            "orphan1",
            {
                "job_id": "orphan1",
                "status": "running",
                "pid": producer.pid,
                "pid_starttime": identity["pid_starttime"],
                "started_unix": int(time.time()) - 3,
            },
        )
        runner.recover_stale_jobs()
        producer.wait(timeout=5)
        self.assertIsNotNone(producer.poll())
        state = json.loads((self.root / "orphan1" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "failed")
        self.assertIn("elapsed_seconds", state)

    def test_second_lock_holder_is_rejected(self) -> None:
        runner.acquire_jobs_lock()
        probe = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; sys.path.insert(0, '/agent/repos/TRANSPORTATION'); "
                    "from commercial.studio_jobs import runner; "
                    f"runner.JOBS_ROOT = __import__('pathlib').Path({str(self.root)!r}); "
                    "runner.acquire_jobs_lock()"
                ),
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(probe.returncode, 0)
        self.assertIn("already owns the job runner", probe.stderr + probe.stdout)

    def test_cancel_records_elapsed_wait(self) -> None:
        started = int(time.time()) - 4
        self._write_state(
            "cancel1",
            {
                "job_id": "cancel1",
                "status": "running",
                "started_unix": started,
                "elapsed_seconds": 1.2,
            },
        )
        state = runner.request_cancel("cancel1")
        self.assertEqual(state["status"], "cancelled")
        self.assertGreaterEqual(state["elapsed_seconds"], 4)

    def test_recovery_records_customer_wait(self) -> None:
        started = int(time.time()) - 6
        self._write_state(
            "restart1",
            {"job_id": "restart1", "status": "running", "started_unix": started},
        )
        runner.recover_stale_jobs()
        state = json.loads((self.root / "restart1" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "failed")
        self.assertGreaterEqual(state["elapsed_seconds"], 6)

    def test_cancel_keeps_producer_starttime_written_after_snapshot(self) -> None:
        self._write_state(
            "race1",
            {"job_id": "race1", "status": "running", "pid": 4242, "started_unix": int(time.time())},
        )
        stale = runner.load_state("race1")
        assert stale is not None
        runner.save_state(
            "race1",
            {"job_id": "race1", "status": "running", "pid": 4242, "pid_starttime": 99},
        )
        stale.update({"status": "cancelled", "message": "Cancellation requested"})
        runner.save_state("race1", stale)
        state = runner.load_state("race1")
        assert state is not None
        self.assertEqual(state["status"], "cancelled")
        self.assertEqual(state["pid"], 4242)
        self.assertEqual(state["pid_starttime"], 99)

    def test_cancelled_job_accepts_later_producer_starttime(self) -> None:
        self._write_state(
            "race2",
            {
                "job_id": "race2",
                "status": "cancelled",
                "pid": 4242,
                "started_unix": int(time.time()),
            },
        )
        runner.save_state(
            "race2",
            {"job_id": "race2", "status": "running", "pid": 4242, "pid_starttime": 77},
        )
        state = runner.load_state("race2")
        assert state is not None
        self.assertEqual(state["status"], "cancelled")
        self.assertEqual(state["pid_starttime"], 77)

    def test_shutdown_does_not_block_on_state_lock(self) -> None:
        jobs = self.root / "jobs"
        jobs.mkdir()
        job = jobs / "lockjob"
        job.mkdir()
        env = os.environ.copy()
        env["STUDIO_JOBS_ROOT"] = str(jobs)
        env["CRYSTAL30_CUSTOMER_PORT"] = "8779"
        env["CRYSTAL30_ROOT"] = str(self.root / "accept")
        server = subprocess.Popen(
            [sys.executable, str(REPO / "commercial/crystal-30s/customer_acceptance/customer_studio_server.py")],
            cwd=str(REPO),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.children.append(server)
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                import urllib.request

                urllib.request.urlopen("http://127.0.0.1:8779/api/health", timeout=0.5).read()
                break
            except OSError:
                time.sleep(0.05)
        else:
            self.fail("isolated server did not start")
        (job / "state.json").write_text(
            json.dumps({"job_id": "lockjob", "status": "running", "started_unix": int(time.time())}) + "\n",
            encoding="utf-8",
        )
        lock_handle = open(job / ".state.lock", "a+", encoding="utf-8")
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        try:
            server.send_signal(signal.SIGTERM)
            time.sleep(0.4)
            self.assertIsNone(server.poll(), "shutdown blocked while the state lock was held")
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        if server.poll() is None:
            server.send_signal(signal.SIGTERM)
        server.wait(timeout=5)
        self.assertIsNotNone(server.poll())
        if server.stdout is not None:
            server.stdout.close()

    def test_cancel_stops_producer_before_pid_is_saved(self) -> None:
        producer = self._spawn_producer("early1")
        self._write_state(
            "early1",
            {"job_id": "early1", "status": "running", "started_unix": int(time.time())},
        )
        runner.request_cancel("early1")
        producer.wait(timeout=5)
        self.assertIsNotNone(producer.poll())
        state = json.loads((self.root / "early1" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
