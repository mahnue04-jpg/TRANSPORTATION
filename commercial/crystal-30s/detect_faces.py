#!/usr/bin/env python3
"""Detect Crystal's face boxes for local Wav2Lip.

Half-resolution detection on every other frame, with linear interpolation for
skipped frames, keeps a cold 30-second pass inside the five-minute production
target. Boxes are scaled back to the source frame, padded, and smoothed the
same way Wav2Lip expects. This script does not rewrite the delivered commercial.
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
METHOD = "half-stride2-v1"
SCALE = 0.5
STRIDE = 2
PADS = (0, 12, 0, 0)
EXPECTED_FRAMES = 721


def smooth(boxes: np.ndarray, window: int = 5) -> np.ndarray:
    out = boxes.copy()
    for index in range(len(out)):
        chunk = boxes[len(boxes) - window :] if index + window > len(boxes) else boxes[index : index + window]
        out[index] = np.mean(chunk, axis=0)
    return out


def interpolate_boxes(
    predictions: list[tuple[float, float, float, float] | None],
    width: int,
    height: int,
    sampled: set[int],
) -> tuple[list[list[float]], list[int]]:
    """Fill stride gaps by lerping neighboring detections; carry on true misses."""
    detected = [index for index, rect in enumerate(predictions) if rect is not None]
    # Only sampled frames can be true detector misses. Unsampled frames stay None
    # until filled by interpolation below.
    missing = sorted(index for index in sampled if predictions[index] is None)
    missing_set = set(missing)
    filled: list[list[float] | None] = [None] * len(predictions)

    for index, rect in enumerate(predictions):
        if rect is not None:
            filled[index] = [float(value) / SCALE for value in rect]
            continue
        if index in missing_set:
            # True miss: placeholder only; the carry-forward pass replaces it.
            filled[index] = [0.0, 0.0, float(width), float(height)]
            continue
        previous = [item for item in detected if item < index]
        following = [item for item in detected if item > index]
        if previous and following:
            left = previous[-1]
            right = following[0]
            blend = (index - left) / (right - left)
            left_box = np.array(predictions[left], dtype=np.float32) / SCALE
            right_box = np.array(predictions[right], dtype=np.float32) / SCALE
            filled[index] = (left_box * (1.0 - blend) + right_box * blend).tolist()
        elif previous:
            filled[index] = [float(value) / SCALE for value in predictions[previous[-1]]]
        elif following:
            filled[index] = [float(value) / SCALE for value in predictions[following[0]]]
        else:
            missing.append(index)
            missing_set.add(index)
            filled[index] = [0.0, 0.0, float(width), float(height)]

    results: list[list[float]] = []
    last: list[float] | None = None
    pady1, pady2, padx1, padx2 = PADS
    for index, rect in enumerate(filled):
        assert rect is not None
        if index in missing_set:
            rect = last if last is not None else [0.0, 0.0, float(width), float(height)]
        else:
            last = rect
        x1 = max(0.0, rect[0] - padx1)
        y1 = max(0.0, rect[1] - pady1)
        x2 = min(float(width), rect[2] + padx2)
        y2 = min(float(height), rect[3] + pady2)
        results.append([x1, y1, x2, y2])
    return results, sorted(missing_set)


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
    if len(frames) != EXPECTED_FRAMES:
        raise SystemExit(f"expected {EXPECTED_FRAMES} frames, found {len(frames)}")

    height, width = frames[0].shape[:2]
    detector = face_detection.FaceAlignment(face_detection.LandmarksType._2D, flip_input=False, device="cpu")
    predictions: list[tuple[float, float, float, float] | None] = [None] * len(frames)
    sample_indexes = list(range(0, len(frames), STRIDE))
    for start in range(0, len(sample_indexes), 8):
        batch_indexes = sample_indexes[start : start + 8]
        batch = [
            cv2.resize(frames[index], (int(width * SCALE), int(height * SCALE)))
            for index in batch_indexes
        ]
        for index, rect in zip(batch_indexes, detector.get_detections_for_batch(np.array(batch))):
            predictions[index] = rect
        if progress_path is not None:
            done = min(len(frames), batch_indexes[-1] + 1)
            progress_path.write_text(
                json.dumps(
                    {
                        "stage": "face-detection",
                        "method": METHOD,
                        "done": done,
                        "total": len(frames),
                        "sampled": len(sample_indexes),
                    }
                ),
                encoding="utf-8",
            )

    results, missing = interpolate_boxes(predictions, width, height, set(sample_indexes))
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
    print(
        json.dumps(
            {
                "method": METHOD,
                "scale": SCALE,
                "stride": STRIDE,
                "frames": int(len(boxes)),
                "missing": int(len(missing)),
                "seconds": round(elapsed, 2),
            }
        )
    )


if __name__ == "__main__":
    main()
