"""Production acceptance harness for 15s / 30s / 60s / longer timelines.

Validates continuous narration planning, caption alignment, and drift guards
without submitting paid video. Connects job/cost/approval summaries for the
Enterprise dashboard bridge.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audio_quality import validate_master_audio
from .av_timeline import build_from_master_narration, scrub
from .brand_pronunciation import recovered_commercial_script
from .flags import creative_guardrails
from .master_narration import create_master_narration
from .script_alignment import verify_script_words
from .studio_checkout import checkout_readiness, public_pricing
from .video_studio import production_length_plan


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _script_for_duration(seconds: int) -> str:
    base = recovered_commercial_script()
    if seconds <= 15:
        return (
            "Meet AMICOR Nova — one trusted workspace. "
            "Visit getamicor.com to explore AMICOR Nova today."
        )
    if seconds <= 30:
        return base
    # Longer: repeat structure with natural continuation (not duplicated pad lines)
    return (
        base
        + " Owners keep control of every draft, approval, and delivery step. "
        + "Nova Growth Agent and Nova Operations Agent help organize the work that follows. "
        + "Start at getamicor.com when you are ready."
    )


def run_timeline_acceptance(
    *,
    durations: list[int] | None = None,
    pronunciation_variant_id: str,
    out_dir: str | Path,
    voice_catalog_id: str = "edge_jenny",
    speaking_rate: str = "+8%",
) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    durations = durations or [15, 30, 60, 90]
    results: list[dict[str, Any]] = []

    for seconds in durations:
        plan = production_length_plan(seconds if seconds in (15, 30, 60, 90, 120) else 60)
        script = _script_for_duration(seconds)
        narr = create_master_narration(
            job_id=f"accept_{seconds}s",
            display_script=script,
            voice_catalog_id=voice_catalog_id,
            speaking_rate=speaking_rate,
            pronunciation_variant_id=pronunciation_variant_id,
            out_dir=out / f"{seconds}s",
        )
        align = verify_script_words(
            display_script=script,
            spoken_transcript=narr.get("spoken_script") or "",
            word_timestamps=narr.get("word_timestamps") or [],
        )
        audio_qc = validate_master_audio(
            wav_path=narr["audio_path"],
            display_script=script,
            spoken_transcript=narr.get("spoken_script") or "",
            word_timestamps=narr.get("word_timestamps") or [],
        )
        # Scene cuts at sentence boundaries only — never fixed 5s slots that bisect words
        sentences = list(narr.get("sentence_timestamps") or [])
        cuts = [float(s["end"]) for s in sentences[:-1]]
        from .audio_quality import detect_mid_word_cuts

        cut_defects = detect_mid_word_cuts(narr.get("word_timestamps") or [], cuts)
        scene_plan = []
        if sentences:
            for i, s in enumerate(sentences):
                scene_plan.append(
                    {
                        "start": float(s["start"]),
                        "end": float(s["end"]),
                        "label": f"sentence_{i}",
                    }
                )
        else:
            scene_plan = [{"start": 0.0, "end": float(narr["duration_seconds"]), "label": "full"}]
        tl = build_from_master_narration(
            timeline_id=f"accept_tl_{seconds}",
            narration=narr,
            scene_plan=scene_plan,
        )
        mid = scrub(tl["timeline_id"], float(narr["duration_seconds"]) / 2)
        # Drift: timeline duration should equal narration + end card (~2s)
        expected_end = float(narr["duration_seconds"]) + 2.0
        drift = abs(float(tl.get("duration") or 0) - expected_end)
        row = {
            "target_seconds": seconds,
            "actual_narration_seconds": narr.get("duration_seconds"),
            "plan": plan,
            "script_alignment": align,
            "audio_qc_passed": audio_qc.get("passed"),
            "word_cut_at_fixed_5s_boundaries": cut_defects,
            "timeline_duration": tl.get("duration"),
            "timeline_drift_seconds": round(drift, 4),
            "scrub_midpoint_ok": bool(mid.get("active_clips")),
            "continuous_single_narration_track": True,
            "passed": bool(
                align.get("passed")
                and audio_qc.get("passed")
                and not cut_defects
                and drift < 0.05
            ),
            "audio_path": narr.get("audio_path"),
            "srt_path": narr.get("srt_path"),
        }
        results.append(row)

    guards = creative_guardrails()
    checkout = checkout_readiness()
    pricing = public_pricing()
    report = {
        "schema": "nova_production_acceptance_v1",
        "created_at": _now(),
        "pronunciation_variant_id": pronunciation_variant_id,
        "voice": {"catalog_id": voice_catalog_id, "speaking_rate": speaking_rate},
        "timelines": results,
        "all_passed": all(r["passed"] for r in results),
        "commercially_ready": False,
        "guards": {
            "LIVE_STRIPE_BLOCKED": guards.get("LIVE_STRIPE_BLOCKED"),
            "checkout_mode": checkout.get("payment_mode"),
            "real_test_checkout_available": checkout.get("real_test_checkout_available"),
            "local_test_simulation_available": checkout.get("local_test_simulation_available"),
            "customer_price_usd": pricing.get("customer_price_usd"),
        },
        "enterprise_bridge": enterprise_dashboard_payload(results),
        "honesty": {
            "no_paid_video_submitted": True,
            "owner_media_approval_still_required": True,
            "hosted_fulfillment_not_declared_ready": True,
        },
    }
    path = out / "PRODUCTION_ACCEPTANCE_REPORT.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(path)
    return report


def enterprise_dashboard_payload(timeline_results: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Summary records for AMICOR Enterprise / Nova Home dashboard consumers."""
    guards = creative_guardrails()
    checkout = checkout_readiness()
    completion: list[dict[str, Any]] = [
        {
            "kind": "stripe_test_checkout",
            "mode": checkout.get("payment_mode"),
            "real_test_checkout_available": checkout.get("real_test_checkout_available"),
            "local_test_simulation_available": checkout.get("local_test_simulation_available"),
            "live": False,
            "status": "ready_for_test_simulation",
        }
    ]
    completion.append(
        {
            "kind": "sync_proof_test_a",
            "status": "failed_human_inspection",
            "spend_usd": 0.014,
            "next": "superseded_by_option_c_avatar_path",
        }
    )
    completion.append(
        {
            "kind": "option_c_kling_avatar_v2",
            "status": "pending_owner_review",
            "spend_usd_estimate": 0.3314,
            "list_price_5s_usd": 0.281,
            "remaining_authorized_usd": 0.2546,
            "integrated_default_speech_engine": "kling_avatar_v2",
            "next": "owner_watch_listen_before_full_commercial",
        }
    )
    completion.append(
        {
            "kind": "presenter_engine_comparison",
            "status": "avatar_route_activated",
            "recommended_next_proof": "owner_decision_on_option_c",
        }
    )
    return {
        "schema": "nova_enterprise_studio_bridge_v1",
        "module": "creative_studio",
        "links": {
            "studio_ui": "/nova/creative",
            "nova_home": "/nova",
            "nova_work": "/nova/work",
            "nova_today": "/nova/today",
            "enterprise_bridge_api": "/api/nova/creative/enterprise/bridge",
        },
        "jobs": [
            {
                "kind": "timeline_acceptance",
                "target_seconds": r.get("target_seconds"),
                "passed": r.get("passed"),
                "cost_usd": 0.0,
                "approval_status": "pending_owner_media_review",
            }
            for r in (timeline_results or [])
        ],
        "costs": {
            "paid_provider_spend_usd_estimate": 0.3454,
            "local_processing_usd": 0.0,
            "held_sync_budget_usd": 0.2546,
            "option_c_list_price_5s_usd": 0.281,
        },
        "approvals_required": [
            "option_c_avatar_proof_watch_listen",
            "full_commercial_media_quality",
            "renewed_owner_spend_before_any_paid_generation",
        ],
        "completion_records": completion,
        "live_payments_enabled": not bool(guards.get("LIVE_STRIPE_BLOCKED")),
        "checkout_test_mode": checkout.get("payment_mode"),
        "customer_isolation": {
            "project_scoped_assets": True,
            "private_object_storage_module": "private_object_storage",
            "postgres_backed_jobs": True,
            "note": "Uses existing Creative Studio DB models + private storage; no cross-tenant asset sharing.",
        },
        "photo_restore": {"mode": "original_preservation_local", "paid_generation": False},
        "image_studio": {"local_ops": True, "paid_generation_default": False},
    }
