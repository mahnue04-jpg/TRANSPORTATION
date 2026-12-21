#!/usr/bin/env python3
"""Isolated Creative Studio customer API for existing Crystal footage.

Serves a customer order UI and runs produce_commercial.py without Cursor,
ChatGPT, paid generation, merge, or deployment.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(os.environ.get("CRYSTAL30_ROOT", "/tmp/crystal-30s-customer-acceptance"))
WORK = Path(os.environ.get("CRYSTAL30_WORK", "/tmp/crystal-30s-customer-work"))
REPO_SCRIPT = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s")
UI_DIR = Path(__file__).resolve().parent
PRODUCE = REPO_SCRIPT / "produce_commercial.py"
ORDERS = ROOT / "orders"
STATE = ROOT / "customer-state.json"
HOST = os.environ.get("CRYSTAL30_CUSTOMER_HOST", "127.0.0.1")
PORT = int(os.environ.get("CRYSTAL30_CUSTOMER_PORT", "8765"))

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


def write_state(payload: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def order_fingerprint(order: dict) -> str:
    blob = json.dumps(order, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


async def _edge_save(text: str, dest: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, "en-US-JennyNeural")
    await communicate.save(str(dest.with_suffix(".mp3")))


def synthesize_voice(lines: list[dict], voice_dir: Path) -> None:
    import asyncio

    voice_dir.mkdir(parents=True, exist_ok=True)
    for row in lines:
        name = row["name"]
        spoken = row.get("spoken") or row["text"]
        mp3 = voice_dir / f"{name}.mp3"
        wav = voice_dir / f"{name}.wav"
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
    job.update({"status": "running", "started_unix": int(time.time())})
    write_state({"active_order_id": order_id, **job})
    try:
        ORDERS.mkdir(parents=True, exist_ok=True)
        order_path = ORDERS / f"{order_id}.json"
        order_path.write_text(json.dumps(order, indent=2), encoding="utf-8")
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
        progress = json.loads((ROOT / "deliver" / "production-progress.json").read_text(encoding="utf-8"))
        timings = json.loads((ROOT / "deliver" / "production-timings.json").read_text(encoding="utf-8"))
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
                "cta_url": order.get("cta_url", "https://getamicor.com"),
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
                    "root": str(ROOT),
                },
            )
            return
        if path == "/api/progress":
            progress_path = ROOT / "deliver" / "production-progress.json"
            payload = {"status": "idle", "message": "Waiting for a customer order"}
            if progress_path.exists():
                payload = json.loads(progress_path.read_text(encoding="utf-8"))
            if STATE.exists():
                payload["job"] = json.loads(STATE.read_text(encoding="utf-8"))
            self._json(200, payload)
            return
        if path == "/api/state":
            payload = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"status": "idle"}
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
        if path != "/api/orders":
            self._json(404, {"error": "not found"})
            return
        products = payload.get("products") or DEFAULT_PRODUCTS
        lines = payload.get("lines") or DEFAULT_LINES
        if int(payload.get("duration_seconds", 30)) != 30:
            self._json(400, {"error": "only 30-second existing-footage orders are enabled in this isolated test"})
            return
        order = {
            "duration_seconds": 30,
            "products": products,
            "lines": lines,
            "cta_url": payload.get("cta_url", "https://getamicor.com"),
            "notes": payload.get("notes", ""),
        }
        order_id = uuid.uuid4().hex[:12]
        with _lock:
            if any(job.get("status") == "running" for job in _jobs.values()):
                self._json(409, {"error": "another order is already producing"})
                return
            _jobs[order_id] = {"order_id": order_id, "status": "queued", "order": order}
        thread = threading.Thread(target=run_produce, args=(order_id, order), daemon=True)
        thread.start()
        self._json(202, {"order_id": order_id, "status": "queued"})

    def log_message(self, fmt: str, *args) -> None:
        print(f"[customer-studio] {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "deliver").mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(json.dumps({"listening": f"http://{HOST}:{PORT}", "root": str(ROOT)}, indent=2), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
