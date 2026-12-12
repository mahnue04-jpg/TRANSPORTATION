#!/usr/bin/env python3
"""Generate three continuous AM ih core voice auditions; ASR-analyze; no paid video."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.nova.creative_studio.brand_pronunciation import (  # noqa: E402
    PREFERRED_VARIANT_ID,
    is_rejected_variant,
)
from app.core.nova.creative_studio.script_alignment import (  # noqa: E402
    analyze_audio_against_script,
    false_positive_root_cause,
)
from app.core.nova.creative_studio.voice_audition_pack import (  # noqa: E402
    PAID_VIDEO_BLOCKED,
    SIMPLIFIED_COMMERCIAL_SCRIPT,
    generate_three_voice_auditions,
)


def main() -> int:
    assert not is_rejected_variant(PREFERRED_VARIANT_ID)
    out = ROOT / "evidence" / "creative_studio" / "voice_corrective_auditions"
    pack = generate_three_voice_auditions(out_dir=out, pronunciation_variant_id=PREFERRED_VARIANT_ID)

    # Also ASR the simplified script display for brand checks summary
    summary = {
        "preferred_variant": PREFERRED_VARIANT_ID,
        "rejected_variant": "ah_mih_kor",
        "display_script": SIMPLIFIED_COMMERCIAL_SCRIPT,
        "paid_block": PAID_VIDEO_BLOCKED,
        "false_positive_root_cause": false_positive_root_cause(),
        "auditions": [],
    }
    for row in pack["auditions"]:
        brand = ((row.get("asr_analysis") or {}).get("alignment") or {}).get("brand_checks")
        summary["auditions"].append(
            {
                "id": row["id"],
                "label": row["label"],
                "duration_seconds": row["duration_seconds"],
                "audio_path": row["audio_path"],
                "asr_transcript": ((row.get("asr_analysis") or {}).get("asr") or {}).get("transcript"),
                "brand_checks": brand,
                "missing_words": ((row.get("asr_analysis") or {}).get("alignment") or {}).get("missing_words"),
                "automated_acceptance": False,
            }
        )
    (out / "OWNER_SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "count": len(summary["auditions"]), "cost_usd": 0.0}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
