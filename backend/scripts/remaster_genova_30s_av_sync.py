#!/usr/bin/env python3
"""Remaster Genova 30s commercial A/V sync from existing assets (no paid providers).

Preserves rejected finals for comparison. LIVE Stripe stays off.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.nova.creative_studio.av_sync_pipeline import (  # noqa: E402
    analyze_freeze_risk,
    assemble_synced_scenes,
    build_master_narration,
    burn_captions,
    captions_from_timeline,
    derive_horizontal,
    estimate_relipsync_cost_usd,
    hybrid_scene_clip,
    measure_speech_bounds,
    write_srt,
)
from app.core.nova.creative_studio.genova_commercial_engine import (  # noqa: E402
    COMMERCIAL_CAPTION_LINES,
    COMMERCIAL_SCRIPT_LINES,
)
from app.core.nova.creative_studio.walking_presenter import (  # noqa: E402
    canonical_spoken_script,
)


def remaster_narration_wavs(shots_dir: Path, out_dir: Path) -> list[Path]:
    """Re-synthesize clearer professional narration (free edge-tts) with pronunciation."""
    import edge_tts
    from app.core.nova.creative_studio.walking_presenter import _ffmpeg

    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    # Slightly slower, clearer delivery.
    voice = "en-US-JennyNeural"
    rate = "-8%"

    async def _one(text: str, mp3: Path) -> None:
        spoken = canonical_spoken_script(text)
        await edge_tts.Communicate(spoken, voice, rate=rate).save(str(mp3))

    for index, line in enumerate(COMMERCIAL_SCRIPT_LINES, start=1):
        mp3 = out_dir / f"shot_{index:02d}_narration_remaster.mp3"
        wav = out_dir / f"shot_{index:02d}_narration_remaster.wav"
        asyncio.run(_one(line, mp3))
        subprocess.run(
            [_ffmpeg(), "-y", "-i", str(mp3), "-ac", "1", "-ar", "24000", str(wav)],
            check=True,
            capture_output=True,
        )
        paths.append(wav)
        # Keep original alongside for evidence
        original = shots_dir / f"shot_{index:02d}_narration.wav"
        if original.is_file():
            shutil.copy2(original, out_dir / f"shot_{index:02d}_narration_original.wav")
    return paths


def main() -> int:
    base = Path(
        os.environ.get("NOVA_GENOVA30S_OUT")
        or ROOT.parent / "evidence" / "creative_studio" / "productions" / "genova_30s"
    )
    shots = base / "shots"
    remaster_dir = base / "remaster_av_sync"
    remaster_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir = remaster_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    rejected_v = base / "genova_30s_commercial_vertical.mp4"
    rejected_h = base / "genova_30s_commercial_horizontal.mp4"
    # Preserve rejected copies for gallery comparison.
    preserved_v = remaster_dir / "REJECTED_genova_30s_commercial_vertical.mp4"
    preserved_h = remaster_dir / "REJECTED_genova_30s_commercial_horizontal.mp4"
    if rejected_v.is_file() and not preserved_v.is_file():
        shutil.copy2(rejected_v, preserved_v)
    if rejected_h.is_file() and not preserved_h.is_file():
        shutil.copy2(rejected_h, preserved_h)

    report: dict = {
        "schema": "nova_genova_30s_av_sync_remaster_v1",
        "live_customer_payments": False,
        "paid_provider_requests": False,
        "owner_approved": False,
        "root_causes": [
            {
                "id": "fixed_five_second_caption_slots",
                "detail": "SRT used 0-5/5-10/... windows while speech often ended by ~1.8-4.2s",
            },
            {
                "id": "assembly_audio_pad_video_short",
                "detail": "Audio apad/atrim forced 5s while lipsync video was ~4.97s, causing cut freezes",
            },
            {
                "id": "lipsync_mouth_through_silence",
                "detail": "Kling lipsync outputs ~5s even when narration was 2.8-4.1s",
            },
            {
                "id": "captions_obscured_presenter",
                "detail": "Oversized burned captions remained for full slots after speech ended",
            },
        ],
    }

    print("Analyzing rejected freeze risk...", flush=True)
    if preserved_v.is_file():
        report["rejected_freeze_analysis"] = analyze_freeze_risk(
            preserved_v,
            [5.05, 10.05, 15.05, 20.05, 25.05],
        )

    print("Remastering narration (edge-tts, free)...", flush=True)
    narration_paths = remaster_narration_wavs(shots, remaster_dir / "narration")
    speech_bounds = [measure_speech_bounds(path).as_dict() for path in narration_paths]
    report["remastered_speech_bounds"] = speech_bounds

    print("Building master narration timeline...", flush=True)
    master = build_master_narration(
        narration_paths,
        remaster_dir / "master_narration.wav",
        gap_seconds=0.28,
    )
    report["master_narration"] = master

    captions = captions_from_timeline(COMMERCIAL_CAPTION_LINES, master["segments"])
    # Remap captions onto the fixed 6×5s program timeline used by hybrid scenes.
    # Each scene is placed at (index-1)*5 with speech relative to scene start.
    program_captions = []
    for index, (line, bounds) in enumerate(zip(COMMERCIAL_CAPTION_LINES, speech_bounds), start=1):
        slot = (index - 1) * 5.0
        start = slot + float(bounds["speech_start"])
        end = slot + float(bounds["speech_end"]) + 0.12
        end = min(slot + 5.0 - 0.05, end)
        program_captions.append(
            type(captions[0])(index=index, start=start, end=end, text=" ".join(line.split()))
        )
    srt_path = remaster_dir / "genova_30s_synced.srt"
    write_srt(program_captions, srt_path)
    report["captions"] = [cue.as_dict() for cue in program_captions]
    report["srt"] = str(srt_path)

    print("Building hybrid lipsync+motion scenes (no paid calls)...", flush=True)
    scene_paths: list[Path] = []
    scene_reports = []
    for index in range(1, 7):
        lipsync = shots / f"shot_{index:02d}_lipsync.mp4"
        motion = shots / f"shot_{index:02d}_i2v.mp4"
        narration = narration_paths[index - 1]
        if not lipsync.is_file() or not motion.is_file():
            raise SystemExit(f"missing shot assets for {index}")
        out = scenes_dir / f"scene_{index:02d}_synced.mp4"
        result = hybrid_scene_clip(
            lipsync_mp4=lipsync,
            motion_mp4=motion,
            narration_wav=narration,
            output_mp4=out,
            target_seconds=5.0,
            speech_pad_seconds=0.2,
        )
        scene_paths.append(out)
        scene_reports.append(result)
        print(
            f"  scene {index}: lipsync_until={result['lipsync_until']:.2f}s aligned={result['aligned']}",
            flush=True,
        )
    report["scenes"] = scene_reports

    print("Assembling vertical with short crossfades...", flush=True)
    vertical_raw = remaster_dir / "genova_30s_synced_vertical_raw.mp4"
    assembly = assemble_synced_scenes(
        scene_paths,
        vertical_raw,
        width=1080,
        height=1920,
        fps=30,
        crossfade_seconds=0.22,
    )
    report["assembly"] = assembly

    print("Burning speech-timed captions...", flush=True)
    vertical_final = remaster_dir / "genova_30s_synced_vertical.mp4"
    captioned = burn_captions(
        vertical_raw,
        srt_path,
        vertical_final,
        end_card_text="getamicor.com",
        font_size=14,
    )
    report["vertical"] = captioned

    print("Deriving horizontal without provider spend...", flush=True)
    horizontal_final = remaster_dir / "genova_30s_synced_horizontal.mp4"
    report["horizontal"] = derive_horizontal(vertical_final, horizontal_final)

    print("Post-remaster freeze analysis...", flush=True)
    report["corrected_freeze_analysis"] = analyze_freeze_risk(
        vertical_final,
        [5.05, 10.05, 15.05, 20.05, 25.05],
    )

    # Extract QC frames + short audio sample check points
    qc = remaster_dir / "qc_frames"
    qc.mkdir(parents=True, exist_ok=True)
    from app.core.nova.creative_studio.walking_presenter import _ffmpeg

    for stamp in ("1.5", "4.5", "7.5", "12.5", "17.0", "22.0", "27.5"):
        subprocess.run(
            [
                _ffmpeg(),
                "-y",
                "-ss",
                stamp,
                "-i",
                str(vertical_final),
                "-frames:v",
                "1",
                str(qc / f"t{stamp.replace('.', '_')}.png"),
            ],
            capture_output=True,
            check=False,
        )

    # Promote corrected finals beside originals (keep rejected names intact).
    corrected_v = base / "genova_30s_commercial_vertical_SYNCED.mp4"
    corrected_h = base / "genova_30s_commercial_horizontal_SYNCED.mp4"
    shutil.copy2(vertical_final, corrected_v)
    shutil.copy2(horizontal_final, corrected_h)
    shutil.copy2(srt_path, base / "genova_30s_synced.srt")
    # Also update canonical photoreal names to synced while keeping rejected backups.
    productions = base.parent
    shutil.copy2(
        vertical_final,
        productions / "C_amicor_commercial_30s_genova_photoreal_SYNCED.mp4",
    )
    shutil.copy2(
        horizontal_final,
        productions / "C_amicor_commercial_30s_genova_photoreal_horizontal_SYNCED.mp4",
    )

    report["outputs"] = {
        "vertical_synced": str(corrected_v),
        "horizontal_synced": str(corrected_h),
        "rejected_vertical_preserved": str(preserved_v),
        "rejected_horizontal_preserved": str(preserved_h),
        "srt": str(base / "genova_30s_synced.srt"),
    }
    report["relipsync_quote_if_still_needed"] = estimate_relipsync_cost_usd()
    report["additional_paid_spend_usd"] = "0.00"
    report["remaining_from_prior_authorization_usd"] = "5.4769"
    report["owner_approval_status"] = "NOT_APPROVED_PENDING_OWNER_REVIEW"

    summary = remaster_dir / "AV_SYNC_REMASTER_REPORT.json"
    summary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    root_report = ROOT.parent / "evidence" / "creative_studio" / "GENOVA_30S_AV_SYNC_CORRECTION_REPORT.json"
    root_report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "vertical": report["outputs"]["vertical_synced"],
        "horizontal": report["outputs"]["horizontal_synced"],
        "paid_spend": report["additional_paid_spend_usd"],
        "rejected_freeze_suspected": report.get("rejected_freeze_analysis", {}).get("freeze_suspected_count"),
        "corrected_freeze_suspected": report.get("corrected_freeze_analysis", {}).get("freeze_suspected_count"),
        "owner_approved": False,
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        err = {
            "schema": "nova_genova_30s_av_sync_remaster_v1",
            "error": f"{type(exc).__name__}: {exc}",
            "paid_provider_requests": False,
            "live_customer_payments": False,
            "owner_approved": False,
        }
        out = Path(os.environ.get("NOVA_GENOVA30S_OUT") or ROOT.parent / "evidence" / "creative_studio" / "productions" / "genova_30s" / "remaster_av_sync")
        out.mkdir(parents=True, exist_ok=True)
        (out / "AV_SYNC_REMASTER_ERROR.json").write_text(json.dumps(err, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(err, indent=2), file=sys.stderr)
        raise SystemExit(1)
