#!/usr/bin/env python3
"""Serve the owner review player with byte-range MP4 responses for mobile playback."""

from __future__ import annotations

import argparse
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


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
        range_header = self.headers.get("Range")
        if not range_header or not range_header.startswith("bytes="):
            return super().send_head()
        start_text, _, end_text = range_header[6:].partition("-")
        start = int(start_text or 0)
        end = int(end_text) if end_text else file_size - 1
        end = min(end, file_size - 1)
        if start > end or start >= file_size:
            self.send_error(416, "Requested range not satisfiable")
            return None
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
