#!/usr/bin/env python3
"""Isolated Creative Studio customer API for existing Crystal footage.

Serves a customer order UI and runs produce_commercial.py without Cursor,
ChatGPT, paid generation, merge, or deployment.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import sys

REPO_ROOT = Path("/agent/repos/TRANSPORTATION")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from commercial.studio_jobs.job_spec import CAPABILITIES, JobSpecError, validate_job_spec
from commercial.studio_jobs.runner import (
    JOBS_ROOT,
    acquire_jobs_lock,
    capability_report,
    active_disk_job,
    job_dir,
    latest_job,
    load_state,
    recover_stale_jobs,
    request_cancel,
    run_job,
    save_state,
    stop_active_jobs,
)

ROOT = Path(os.environ.get("CRYSTAL30_ROOT", "/tmp/crystal-30s-customer-acceptance"))
WORK = Path(os.environ.get("CRYSTAL30_WORK", "/tmp/crystal-30s-customer-work"))
REPO_SCRIPT = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s")
UI_DIR = Path(__file__).resolve().parent
PRODUCE = REPO_SCRIPT / "produce_commercial.py"
ORDERS = ROOT / "orders"
STATE = ROOT / "customer-state.json"
HOST = os.environ.get("CRYSTAL30_CUSTOMER_HOST", "127.0.0.1")
PORT = int(os.environ.get("CRYSTAL30_CUSTOMER_PORT", "8765"))
SAFE_LINE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DEFAULT_CTA = "https://getamicor.com"

DEFAULT_PRODUCTS = [
    "personal",
    "business",
    "growth",
    "operations",
    "work",
    "studio",
]
DEFAULT_LINES = [
    {"name": "intro", "start": 0.12, "text": "Meet AMICOR.", "spoken": "Meet AH-mih-kor."},
    {
        "name": "personal",
        "start": 1.42,
        "text": "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
        "spoken": "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
    },
    {
        "name": "business",
        "start": 5.72,
        "text": "VoiceLedger Pro Business manages company finances and tax reserves.",
        "spoken": "VoiceLedger Pro Business manages company finances and tax reserves.",
    },
    {
        "name": "growth",
        "start": 10.64,
        "text": "Growth Agent plans your marketing.",
        "spoken": "Growth Agent plans your marketing.",
    },
    {
        "name": "operations",
        "start": 13.52,
        "text": "Operations Agent prepares tasks for your review.",
        "spoken": "Operations Agent prepares tasks for your review.",
    },
    {
        "name": "work",
        "start": 17.42,
        "text": "Work & Revenue tracks business opportunities.",
        "spoken": "Work and Revenue tracks business opportunities.",
    },
    {
        "name": "studio",
        "start": 20.78,
        "text": "Creative Studio plans your productions.",
        "spoken": "Creative Studio plans your productions.",
    },
    {
        "name": "close",
        "start": 24.12,
        "text": "Explore AMICOR at getamicor.com.",
        "spoken": "Explore AH-mih-kor at get AH-mih-kor dot com.",
    },
]

_lock = threading.Lock()
_jobs: dict[str, dict] = {}


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".partial")
    temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    for _ in range(8):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            time.sleep(0.05)
    return None


def write_state(payload: dict) -> None:
    write_json(STATE, payload)


def write_order_progress(order_id: str, status: str, message: str, percent: int = 2) -> None:
    write_json(
        ROOT / "deliver" / "production-progress.json",
        {
            "status": status,
            "stage": "order",
            "percent": percent,
            "message": message,
            "elapsed_seconds": 0,
            "order_id": order_id,
            "updated_unix": int(time.time()),
        },
    )


def order_fingerprint(order: dict) -> str:
    blob = json.dumps(order, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def safe_https_url(value: object) -> str:
    text = str(value or DEFAULT_CTA).strip() or DEFAULT_CTA
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("CTA must be an https URL")
    return text


def normalize_lines(raw_lines: object) -> list[dict]:
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ValueError("script lines are required")
    if len(raw_lines) > 8:
        raise ValueError("30-second orders support at most 8 caption lines")
    lines = []
    seen: set[str] = set()
    for index, row in enumerate(raw_lines):
        if not isinstance(row, dict):
            raise ValueError("each script line must be an object")
        name = str(row.get("name") or f"line{index}")
        if not SAFE_LINE_NAME.fullmatch(name):
            raise ValueError(f"unsafe line name: {name}")
        if name in seen:
            raise ValueError(f"duplicate line name: {name}")
        seen.add(name)
        text = str(row.get("text") or "").strip()
        if not text:
            raise ValueError(f"line {name} is empty")
        lines.append(
            {
                "name": name,
                "start": float(row.get("start", index * 3.5)),
                "text": text,
                "spoken": str(row.get("spoken") or text),
            }
        )
    return lines


async def _edge_save(text: str, dest: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, "en-US-JennyNeural")
    await communicate.save(str(dest.with_suffix(".mp3")))


def synthesize_voice(lines: list[dict], voice_dir: Path) -> None:
    import asyncio

    voice_dir.mkdir(parents=True, exist_ok=True)
    voice_root = voice_dir.resolve()
    for row in lines:
        name = row["name"]
        if not SAFE_LINE_NAME.fullmatch(name):
            raise ValueError(f"unsafe line name: {name}")
        spoken = row.get("spoken") or row["text"]
        mp3 = (voice_dir / f"{name}.mp3").resolve()
        wav = (voice_dir / f"{name}.wav").resolve()
        if voice_root not in mp3.parents or voice_root not in wav.parents:
            raise ValueError(f"line name escaped voice directory: {name}")
        asyncio.run(_edge_save(spoken, mp3))
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp3), "-ac", "1", "-ar", "48000", str(wav)],
            check=True,
            capture_output=True,
        )


def invalidate_order_caches() -> None:
    cache = ROOT / "cache"
    work = WORK
    for name in (
        "lipsync.key",
        "lipsync.mp4",
        "delivery.key",
        "face.key",
        "face_boxes.npz",
        "face-progress.json",
        "narration-lipsync-pad.wav",
        "composite.stamp",
        "pre-lipsync.stamp",
    ):
        path = cache / name
        if path.exists():
            path.unlink()
    silent = work / "composited-silent.mp4"
    if silent.exists():
        silent.unlink()
    pre = ROOT / "deliver" / "crystal-product-commercial-30s-pre-lipsync.mp4"
    if pre.exists():
        pre.unlink()


def run_produce(order_id: str, order: dict) -> None:
    started = time.perf_counter()
    job = _jobs[order_id]
    job.update({"status": "running", "message": "Preparing customer order", "started_unix": int(time.time())})
    write_state({"active_order_id": order_id, **job})
    write_order_progress(order_id, "running", "Preparing customer order")
    try:
        ORDERS.mkdir(parents=True, exist_ok=True)
        order_path = ORDERS / f"{order_id}.json"
        write_json(order_path, order)
        voice_dir = ROOT / "voice-orders" / order_id
        synthesize_voice(order["lines"], voice_dir)
        previous = STATE.parent / "last-order.fingerprint"
        fingerprint = order_fingerprint(order)
        prior = previous.read_text(encoding="utf-8").strip() if previous.exists() else ""
        if prior != fingerprint:
            # New or first customer revision must not reuse another order's lip-sync.
            invalidate_order_caches()
            job["cache_invalidated"] = True
        else:
            job["cache_invalidated"] = False
        previous.write_text(fingerprint + "\n", encoding="utf-8")

        env = os.environ.copy()
        env.update(
            {
                "CRYSTAL30_ROOT": str(ROOT),
                "CRYSTAL30_WORK": str(WORK),
                "CRYSTAL30_VOICE": str(voice_dir),
                "CRYSTAL30_ORDER_PATH": str(order_path),
                "CRYSTAL30_ISOLATED": "1",
                "CRYSTAL30_REPO_DELIVER": str(ROOT / "deliver"),
            }
        )
        process = subprocess.Popen(
            ["python3", str(PRODUCE)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        job["pid"] = process.pid
        log_path = ROOT / "deliver" / f"order-{order_id}.log"
        lines: list[str] = []
        assert process.stdout is not None
        for line in process.stdout:
            lines.append(line)
            if len(lines) % 20 == 0:
                log_path.write_text("".join(lines[-200:]), encoding="utf-8")
        code = process.wait()
        log_path.write_text("".join(lines[-400:]), encoding="utf-8")
        if code != 0:
            raise SystemExit(f"produce failed with exit {code}")
        progress = read_json(ROOT / "deliver" / "production-progress.json") or {}
        timings = read_json(ROOT / "deliver" / "production-timings.json") or {}
        commercial = ROOT / "deliver" / "crystal-product-commercial-30s.mp4"
        # Customer-facing review page for this isolated order.
        review = ROOT / "deliver" / "customer-review.html"
        shutil.copy2(UI_DIR / "customer_order_ui.html", review)
        job.update(
            {
                "status": "complete",
                "elapsed_seconds": round(time.perf_counter() - started, 2),
                "progress": progress,
                "timings": timings,
                "commercial": str(commercial),
                "commercial_sha256": hashlib.sha256(commercial.read_bytes()).hexdigest()
                if commercial.exists()
                else None,
                "review_url": "/customer-review.html",
                "video_url": "/crystal-product-commercial-30s.mp4",
                "cta_url": order.get("cta_url", DEFAULT_CTA),
            }
        )
    except BaseException as error:  # noqa: BLE001 - surface timeouts/SystemExit too
        if isinstance(error, KeyboardInterrupt):
            raise
        job.update(
            {
                "status": "failed",
                "error": str(error),
                "elapsed_seconds": round(time.perf_counter() - started, 2),
            }
        )
        write_order_progress(order_id, "failed", str(error), percent=100)
    write_state({"active_order_id": order_id, **job})


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, indent=2).encode("utf-8"), "application/json")

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in {"/", "/index.html", "/customer"}:
            body = (UI_DIR / "customer_order_ui.html").read_bytes()
            self._send(200, body, "text/html; charset=utf-8")
            return
        if path == "/api/health":
            self._json(
                200,
                {
                    "ok": True,
                    "isolated": True,
                    "cursor_required": False,
                    "chatgpt_required": False,
                    "paid_generation": False,
                    "general_job_runner": True,
                    "crystal_demo_is_not_product_readiness": True,
                    "root": str(ROOT),
                    "jobs_root": str(JOBS_ROOT),
                },
            )
            return
        if path == "/api/capabilities":
            self._json(200, capability_report())
            return
        if path == "/api/jobs/latest":
            state = latest_job()
            if not state:
                self._json(404, {"error": "no jobs"})
                return
            self._json(200, state)
            return
        if path.startswith("/api/jobs/"):
            job_id = path.rsplit("/", 1)[-1]
            state = load_state(job_id)
            if not state:
                self._json(404, {"error": "job not found"})
                return
            self._json(200, state)
            return
        if path.startswith("/jobs/"):
            parts = path.strip("/").split("/")
            if len(parts) == 3:
                candidate = job_dir(parts[1]) / "deliver" / parts[2]
                if candidate.exists() and candidate.is_file():
                    data = candidate.read_bytes()
                    ctype = "video/mp4" if candidate.suffix == ".mp4" else "application/octet-stream"
                    self._send(200, data, ctype)
                    return
            self._json(404, {"error": "not found"})
            return
        if path == "/api/progress":
            payload = {"status": "idle", "message": "Waiting for a customer order"}
            parsed = read_json(ROOT / "deliver" / "production-progress.json")
            if parsed:
                payload = parsed
            job = read_json(STATE)
            if job:
                payload["job"] = job
                if job.get("status") == "failed":
                    payload["status"] = "failed"
                    payload["message"] = job.get("error") or payload.get("message")
                elif job.get("status") == "queued":
                    payload["status"] = "queued"
                    payload["message"] = job.get("message") or payload.get("message")
                elif job.get("status") == "running":
                    # Keep the producer stage message once production has started.
                    payload["status"] = payload.get("status") if payload.get("status") not in {None, "idle", "complete"} else "running"
                if job.get("order_id"):
                    payload["order_id"] = job["order_id"]
            self._json(200, payload)
            return
        if path == "/api/state":
            payload = read_json(STATE) or {"status": "idle"}
            self._json(200, payload)
            return
        # Static deliverables from the isolated root.
        deliver = ROOT / "deliver"
        candidate = deliver / path.lstrip("/")
        if candidate.exists() and candidate.is_file() and deliver in candidate.resolve().parents:
            data = candidate.read_bytes()
            ctype = "application/octet-stream"
            if candidate.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            elif candidate.suffix == ".json":
                ctype = "application/json"
            elif candidate.suffix == ".mp4":
                ctype = "video/mp4"
            elif candidate.suffix == ".wav":
                ctype = "audio/wav"
            self._send(200, data, ctype)
            return
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._json(400, {"error": "invalid json"})
            return
        if path.startswith("/api/jobs/") and path.endswith("/cancel"):
            job_id = path.split("/")[3]
            state = load_state(job_id)
            if not state:
                self._json(404, {"error": "job not found"})
                return
            if state.get("status") in {"complete", "failed", "cancelled"}:
                self._json(409, {"error": "job already finished", "job": state})
                return
            self._json(200, request_cancel(job_id))
            return
        if path == "/api/jobs":
            try:
                spec = validate_job_spec(payload)
            except (JobSpecError, TypeError, ValueError) as error:
                self._json(400, {"error": str(error)})
                return
            job_id = uuid.uuid4().hex[:12]
            with _lock:
                if any(job.get("status") in {"queued", "running"} for job in _jobs.values()) or active_disk_job():
                    self._json(409, {"error": "another job is already producing"})
                    return
                _jobs[job_id] = {"job_id": job_id, "status": "queued", "spec": spec}
                save_state(job_id, {"job_id": job_id, "status": "queued", "message": "Job accepted", "spec": spec})
            thread = threading.Thread(target=_run_general_job, args=(job_id, spec), daemon=True)
            thread.start()
            self._json(202, {"job_id": job_id, "status": "queued"})
            return
        if path != "/api/orders":
            self._json(404, {"error": "not found"})
            return
        try:
            products = payload.get("products") or DEFAULT_PRODUCTS
            if not isinstance(products, list) or not products:
                raise ValueError("select at least one product")
            lines = normalize_lines(payload.get("lines") or DEFAULT_LINES)
            cta_url = safe_https_url(payload.get("cta_url", DEFAULT_CTA))
            if int(payload.get("duration_seconds", 30)) != 30:
                raise ValueError("only 30-second existing-footage orders are enabled in this isolated test")
        except (TypeError, ValueError) as error:
            self._json(400, {"error": str(error)})
            return
        order = {
            "duration_seconds": 30,
            "products": [str(item) for item in products],
            "lines": lines,
            "cta_url": cta_url,
            "notes": payload.get("notes", ""),
        }
        order_id = uuid.uuid4().hex[:12]
        queued = {
            "order_id": order_id,
            "status": "queued",
            "order": order,
            "message": "Order accepted",
        }
        with _lock:
            if any(job.get("status") in {"queued", "running"} for job in _jobs.values()):
                self._json(409, {"error": "another order is already producing"})
                return
            _jobs[order_id] = queued
            write_state({"active_order_id": order_id, **queued})
            write_order_progress(order_id, "queued", "Order accepted", percent=1)
        thread = threading.Thread(target=run_produce, args=(order_id, order), daemon=True)
        thread.start()
        self._json(202, {"order_id": order_id, "status": "queued"})

    def log_message(self, fmt: str, *args) -> None:
        print(f"[customer-studio] {self.address_string()} {fmt % args}", flush=True)


def _run_general_job(job_id: str, spec: dict) -> None:
    _jobs[job_id]["status"] = "running"
    state = run_job(job_id, spec)
    _jobs[job_id] = state


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "deliver").mkdir(parents=True, exist_ok=True)
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError as error:
        raise SystemExit(f"cannot bind {HOST}:{PORT}: {error}") from error
    try:
        acquire_jobs_lock()
    except SystemExit:
        server.server_close()
        raise
    recover_stale_jobs()
    shutdown_thread: threading.Thread | None = None

    def _stop(signum: int, frame: object) -> None:
        # Signal handlers run on the main thread. Do not take the state lock here:
        # that thread may already hold it inside save_state.
        nonlocal shutdown_thread
        if shutdown_thread is not None and shutdown_thread.is_alive():
            return

        def _shutdown() -> None:
            try:
                stop_active_jobs()
            except Exception as error:  # noqa: BLE001 - still stop the server
                print(f"[customer-studio] shutdown job stop failed: {error}", flush=True)
            finally:
                server.shutdown()

        thread = threading.Thread(target=_shutdown, daemon=True)
        try:
            thread.start()
        except Exception as error:  # noqa: BLE001 - a later signal can retry
            print(f"[customer-studio] shutdown thread failed to start: {error}", flush=True)
            return
        shutdown_thread = thread

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    print(json.dumps({"listening": f"http://{HOST}:{PORT}", "root": str(ROOT)}, indent=2), flush=True)
    try:
        server.serve_forever()
    finally:
        stop_active_jobs()
        server.server_close()


if __name__ == "__main__":
    main()
