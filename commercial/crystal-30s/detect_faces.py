#!/usr/bin/env python3
"""Detect Crystal's face boxes for local Wav2Lip.

Half-resolution detection keeps a cold 30-second pass inside the production
time target. Boxes are scaled back to the source frame, padded, and smoothed
the same way Wav2Lip expects. This script does not rewrite the delivered
commercial.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

WAV2LIP = Path("/tmp/wav2lip/Wav2Lip")
METHOD = "half-v1"
PADS = (0, 12, 0, 0)


def smooth(boxes: np.ndarray, window: int = 5) -> np.ndarray:
    out = boxes.copy()
    for index in range(len(out)):
        chunk = boxes[len(boxes) - window :] if index + window > len(boxes) else boxes[index : index + window]
        out[index] = np.mean(chunk, axis=0)
    return out


def detect(video: Path, progress_path: Path | None = None) -> tuple[np.ndarray, np.ndarray, float]:
    sys.path.insert(0, str(WAV2LIP))
    import face_detection

    started = time.perf_counter()
    capture = cv2.VideoCapture(str(video))
    frames: list[np.ndarray] = []
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(frame)
    capture.release()
    if len(frames) != 721:
        raise SystemExit(f"expected 721 frames, found {len(frames)}")

    detector = face_detection.FaceAlignment(face_detection.LandmarksType._2D, flip_input=False, device="cpu")
    predictions = []
    for start in range(0, len(frames), 8):
        batch = [cv2.resize(frame, (360, 640)) for frame in frames[start : start + 8]]
        predictions.extend(detector.get_detections_for_batch(np.array(batch)))
        if progress_path is not None:
            done = min(len(frames), start + 8)
            progress_path.write_text(
                json.dumps({"stage": "face-detection", "done": done, "total": len(frames)}),
                encoding="utf-8",
            )

    height, width = frames[0].shape[:2]
    pady1, pady2, padx1, padx2 = PADS
    results = []
    missing: list[int] = []
    last = None
    for index, rect in enumerate(predictions):
        if rect is None:
            missing.append(index)
            rect = last if last is not None else [0, 0, width, height]
        else:
            rect = [float(value) * 2 for value in rect]
            last = rect
        x1 = max(0, rect[0] - padx1)
        y1 = max(0, rect[1] - pady1)
        x2 = min(width, rect[2] + padx2)
        y2 = min(height, rect[3] + pady2)
        results.append([x1, y1, x2, y2])
    smoothed = smooth(np.array(results, dtype=np.float32))
    # Wav2Lip cache order is y1, y2, x1, x2.
    boxes = np.stack([smoothed[:, 1], smoothed[:, 3], smoothed[:, 0], smoothed[:, 2]], axis=1)
    return np.rint(boxes).astype(np.int32), np.array(missing, dtype=np.int32), time.perf_counter() - started


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--outfile", required=True)
    parser.add_argument("--progress")
    args = parser.parse_args()
    boxes, missing, elapsed = detect(Path(args.video), Path(args.progress) if args.progress else None)
    Path(args.outfile).parent.mkdir(parents=True, exist_ok=True)
    np.savez(args.outfile, boxes=boxes, missing=missing)
    print(json.dumps({"method": METHOD, "frames": int(len(boxes)), "missing": int(len(missing)), "seconds": round(elapsed, 2)}))


if __name__ == "__main__":
    main()
