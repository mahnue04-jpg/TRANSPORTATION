"""Accept HTTP before Uvicorn and the Nova package are imported.

Render's free instance was returning HTTP 502 until a second Python process
finished importing the application. This listener binds the port first and
answers health checks and the Twilio webhook with the same fallback TwiML.
It never opens a media stream or reserves a test attempt.
"""

from __future__ import annotations

import socket
import threading
from urllib.parse import parse_qs

from app.receptionist_signature import (
    ReceptionistSignatureError,
    public_request_url,
    validate_receptionist_signature,
)

FALLBACK_TWIML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<Response>"
    "<Say>Thank you for calling Rose Garden. The receptionist is unavailable right now. "
    "Please call back in a moment.</Say>"
    "<Hangup/>"
    "</Response>"
)
REJECT_TWIML = (
    '<?xml version="1.0" encoding="UTF-8"?><Response><Reject/></Response>'
)

_MAX_REQUEST_BYTES = 65536


def open_listening_socket(host: str, port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(128)
    sock.settimeout(0.2)
    return sock


def start_fallback_acceptor(sock: socket.socket) -> tuple[threading.Thread, threading.Event]:
    stop = threading.Event()
    thread = threading.Thread(
        target=_accept_loop,
        args=(sock, stop),
        name="receptionist-early-http",
        daemon=True,
    )
    thread.start()
    bound = sock.getsockname()
    print(f"[receptionist-early] port {bound[1]} accepting fallback", flush=True)
    return thread, stop


def stop_fallback_acceptor(thread: threading.Thread, stop: threading.Event) -> None:
    stop.set()
    thread.join(timeout=2)


def _preload_voice_routes() -> None:
    from app.receptionist_runtime import preload_voice_routes

    preload_voice_routes()


def serve_runtime(port: int) -> None:
    """Bind immediately, then hand the same socket to Uvicorn.

    The voice-route import starts after the port is accepting and overlaps
    the Uvicorn import. The early listener keeps answering until both finish.
    """
    sock = open_listening_socket("0.0.0.0", port)
    thread, stop = start_fallback_acceptor(sock)
    voice_thread = threading.Thread(
        target=_preload_voice_routes,
        name="receptionist-voice-preload",
        daemon=True,
    )
    voice_thread.start()
    try:
        import uvicorn

        from app.receptionist_runtime import app

        config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="info", access_log=False)
        server = uvicorn.Server(config)
        voice_thread.join(timeout=30)
    except Exception:
        stop_fallback_acceptor(thread, stop)
        sock.close()
        raise
    stop_fallback_acceptor(thread, stop)
    sock.settimeout(None)
    sock.setblocking(False)
    print("[receptionist-early] handing port to uvicorn", flush=True)
    server.run(sockets=[sock])


def _accept_loop(sock: socket.socket, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            conn, _addr = sock.accept()
        except socket.timeout:
            continue
        except OSError:
            return
        try:
            _handle_connection(conn)
        except Exception:
            try:
                conn.close()
            except OSError:
                pass


def _handle_connection(conn: socket.socket) -> None:
    conn.settimeout(2)
    try:
        raw = _read_request(conn)
        status, content_type, body = _dispatch(raw)
        payload = body.encode("utf-8")
        header = (
            f"HTTP/1.1 {status}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(payload)}\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii")
        conn.sendall(header + payload)
    finally:
        conn.close()


def _read_request(conn: socket.socket) -> bytes:
    chunks = bytearray()
    while b"\r\n\r\n" not in chunks and len(chunks) < _MAX_REQUEST_BYTES:
        piece = conn.recv(4096)
        if not piece:
            break
        chunks.extend(piece)
    header, _, rest = bytes(chunks).partition(b"\r\n\r\n")
    length = 0
    for line in header.decode("latin1", errors="replace").split("\r\n"):
        if line.lower().startswith("content-length:"):
            try:
                length = int(line.split(":", 1)[1].strip())
            except ValueError:
                length = 0
    length = max(0, min(length, _MAX_REQUEST_BYTES))
    while len(rest) < length and len(chunks) < _MAX_REQUEST_BYTES:
        piece = conn.recv(4096)
        if not piece:
            break
        rest += piece
        chunks.extend(piece)
    return header + b"\r\n\r\n" + rest[:length]


def _dispatch(raw: bytes) -> tuple[str, str, str]:
    header_bytes, _, body = raw.partition(b"\r\n\r\n")
    lines = header_bytes.decode("latin1", errors="replace").split("\r\n")
    request = lines[0] if lines else ""
    parts = request.split(" ")
    method = parts[0] if parts else ""
    target = parts[1] if len(parts) > 1 else "/"
    path = target.split("?", 1)[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    if method == "GET" and path in {"/api/health/live", "/api/health/readiness"}:
        return "200 OK", "application/json", '{"status":"ok","runtime":"receptionist-early","voice_ready":false}'
    if method == "POST" and path.endswith("/voice/twilio/webhook"):
        return _webhook_response(path, headers, body)
    return "503 Service Unavailable", "text/plain", "receptionist starting"


def _webhook_response(path: str, headers: dict[str, str], body: bytes) -> tuple[str, str, str]:
    import os

    parsed = parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
    params = {key: values[-1] if values else "" for key, values in parsed.items()}
    host = headers.get("host") or "localhost"
    url = public_request_url(
        request_url=f"https://{host}{path}",
        headers=headers,
    )
    try:
        validate_receptionist_signature(
            url=url,
            params=params,
            signature_header=headers.get("x-twilio-signature"),
            auth_token=str(os.getenv("TWILIO_AUTH_TOKEN") or "").strip() or None,
        )
    except ReceptionistSignatureError as exc:
        return f"{exc.http_status} {_reason(exc.http_status)}", "application/xml", REJECT_TWIML
    return "200 OK", "application/xml", FALLBACK_TWIML


def _reason(status: int) -> str:
    if status == 401:
        return "Unauthorized"
    if status == 403:
        return "Forbidden"
    if status == 503:
        return "Service Unavailable"
    return "Error"
