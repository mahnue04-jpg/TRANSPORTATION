#!/usr/bin/env python3
"""Serve the owner review player with byte-range MP4 responses for mobile playback."""

from __future__ import annotations

import argparse
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def parse_byte_range(header: str | None, file_size: int) -> tuple[int, int] | None | str:
    """Return (start, end), None for a full response, or 'unsatisfiable'."""
    if not header:
        return None
    text = header.strip()
    if not text.lower().startswith("bytes="):
        return None
    spec = text.split("=", 1)[1].strip()
    if not spec or "," in spec or "-" not in spec:
        return "unsatisfiable"
    start_text, end_text = spec.split("-", 1)
    if start_text == "" and end_text == "":
        return "unsatisfiable"
    if start_text == "":
        if not end_text.isdigit():
            return "unsatisfiable"
        suffix = int(end_text)
        if suffix <= 0 or file_size <= 0:
            return "unsatisfiable"
        start = max(0, file_size - suffix)
        return start, file_size - 1
    if not start_text.isdigit() or (end_text and not end_text.isdigit()):
        return "unsatisfiable"
    start = int(start_text)
    end = int(end_text) if end_text else file_size - 1
    if file_size <= 0 or start >= file_size or start > end:
        return "unsatisfiable"
    return start, min(end, file_size - 1)


class RangeHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mp4": "video/mp4",
        ".html": "text/html; charset=utf-8",
    }

    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path) or not os.path.isfile(path):
            return super().send_head()
        file_size = os.path.getsize(path)
        parsed = parse_byte_range(self.headers.get("Range"), file_size)
        if parsed is None:
            return super().send_head()
        if parsed == "unsatisfiable":
            self.send_error(416, "Requested range not satisfiable")
            return None
        start, end = parsed
        handle = open(path, "rb")
        handle.seek(start)
        self.range = (start, end)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        return handle

    def copyfile(self, source, outputfile):
        bounds = getattr(self, "range", None)
        if not bounds:
            return super().copyfile(source, outputfile)
        start, end = bounds
        remaining = end - start + 1
        while remaining > 0:
            chunk = source.read(min(64 * 1024, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)
        self.range = None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/opt/cursor/artifacts/commercial-review")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    root = Path(args.root)
    os.chdir(root)
    ThreadingHTTPServer(("127.0.0.1", args.port), RangeHandler).serve_forever()


if __name__ == "__main__":
    main()
