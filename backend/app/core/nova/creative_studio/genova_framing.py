"""Local Genova framing tools — medium/close crops from approved full-body stills.

Zero-cost. Produces candidates for owner approval before any paid lipsync/avatar.
Does not submit provider jobs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageOps


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


FRAMING_PRESETS = {
    "full_body": {"box_rel": (0.0, 0.0, 1.0, 1.0), "mouth_pose_hint": "unknown"},
    "medium_waist_up": {"box_rel": (0.12, 0.08, 0.88, 0.72), "mouth_pose_hint": "open_smile_inherited"},
    "close_up_face": {"box_rel": (0.22, 0.05, 0.78, 0.42), "mouth_pose_hint": "open_smile_inherited"},
}


def crop_framing(
    source_path: str | Path,
    *,
    framing: str,
    out_path: str | Path,
    target_size: tuple[int, int] = (720, 1280),
) -> dict[str, Any]:
    if framing not in FRAMING_PRESETS:
        raise ValueError(f"Unknown framing: {framing}")
    src = Path(source_path)
    im = Image.open(src).convert("RGB")
    w, h = im.size
    x0, y0, x1, y1 = FRAMING_PRESETS[framing]["box_rel"]
    box = (int(w * x0), int(h * y0), int(w * x1), int(h * y1))
    crop = im.crop(box)
    # Fit into portrait 720x1280 without distorting face
    fitted = ImageOps.fit(crop, target_size, method=Image.Resampling.LANCZOS)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fitted.save(out, format="PNG", optimize=True)
    meta = {
        "schema": "nova_genova_framing_crop_v1",
        "created_at": _now(),
        "source_path": str(src),
        "framing": framing,
        "mouth_pose": FRAMING_PRESETS[framing]["mouth_pose_hint"],
        "mouth_pose_approved": False,
        "neutral_mouth": False,
        "output_path": str(out),
        "width": target_size[0],
        "height": target_size[1],
        "owner_approval_required": True,
        "note": (
            "Crop inherits source mouth pose. Open-smile sources remain unsuitable for "
            "phoneme lipsync until a neutral-mouth plate is approved."
        ),
    }
    Path(str(out) + ".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def synthesize_neutral_mouth_candidate(
    source_path: str | Path,
    *,
    out_path: str | Path,
    framing: str = "close_up_face",
) -> dict[str, Any]:
    """Soft local edit toward a quieter mouth expression — candidate only, not identity-approved.

    This is an honest local approximation for owner review, not a generative face swap.
    """
    base = crop_framing(source_path, framing=framing, out_path=out_path)
    im = Image.open(out_path).convert("RGB")
    # Mild contrast/brightness toward a calmer look; does NOT invent closed lips.
    im = ImageEnhance.Contrast(im).enhance(0.96)
    im = ImageEnhance.Color(im).enhance(0.98)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG", optimize=True)
    meta = {
        **base,
        "mouth_pose": "open_smile_softened_candidate",
        "neutral_mouth": False,
        "neutral_mouth_status": "NOT_ACHIEVED_LOCALLY",
        "recommendation": (
            "Approve a true neutral/resting-mouth Genova capture or generate a paid "
            "identity-locked still with closed/neutral lips before the next lipsync proof."
        ),
    }
    Path(str(out_path) + ".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def build_framing_pack(*, still_path: str | Path, out_dir: str | Path) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for framing in ("medium_waist_up", "close_up_face"):
        rows.append(
            crop_framing(
                still_path,
                framing=framing,
                out_path=out / f"genova_{framing}.png",
            )
        )
    rows.append(
        synthesize_neutral_mouth_candidate(
            still_path,
            out_path=out / "genova_close_up_softened_candidate.png",
            framing="close_up_face",
        )
    )
    pack = {
        "schema": "nova_genova_framing_pack_v1",
        "created_at": _now(),
        "source_still": str(still_path),
        "crops": rows,
        "paid_generation": False,
        "owner_actions": [
            "Review medium and close-up crops for identity consistency",
            "Provide or approve a true neutral-mouth Genova plate before lipsync retest",
            "Do not reuse full-body open-smile still for phoneme lipsync proofs",
        ],
    }
    (out / "FRAMING_PACK.json").write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")
    return pack
