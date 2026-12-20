"""Export Creative Studio project packages (JSON / Markdown). No publishing."""

from __future__ import annotations

import json
from typing import Any

from app.core.nova.creative_studio.click_destinations import classify_destination, replacement_pack
from app.core.nova.creative_studio.commercial_rights import customer_delivery_rights


STATIC_PREVIEW_RENDER_MODES = {
    "local_walking_commercial_15s",
    "local_walking_commercial_30s",
    "local_walking_commercial_60s",
    "local_walking_presenter_lipsync",
    "offline_montage_not_lipsync",
    "local_motion_not_slideshow",
    "ffmpeg_compat_stills",
    "browser_artwork_slideshow",
    "scene_clip_normalize_then_concat",
    "scene_clip_concat_copy",
}


def genuine_motion_certified(metadata: dict[str, Any] | None) -> bool:
    """Fail closed unless metadata explicitly certifies genuine AI motion.

    `commercial_slideshow=False` is not motion proof. Static previews, legacy
    assets, and conflicting flags never certify.
    """
    meta = metadata or {}
    if meta.get("preview_only") is True:
        return False
    if meta.get("commercial_slideshow") is True:
        return False
    if meta.get("illustrated_fallback") is True:
        return False
    if str(meta.get("quality_state") or "").strip().upper() == "PREVIEW_ONLY":
        return False
    if str(meta.get("render_mode") or "") in STATIC_PREVIEW_RENDER_MODES:
        return False
    if meta.get("true_ai_motion_synthesis") is not True:
        return False
    if meta.get("lip_sync") is False or meta.get("body_lipsync") is False:
        return False
    if meta.get("real_motion") is False:
        return False
    return True


def export_project_package(payload: dict[str, Any], *, fmt: str = "json") -> dict[str, Any]:
    fmt_norm = str(fmt or "json").strip().lower()
    if fmt_norm not in {"json", "markdown", "md", "text"}:
        raise ValueError("Unsupported export format")

    project = payload.get("project") or {}
    assets = payload.get("assets") or []
    scenes = payload.get("scenes") or []
    brand = payload.get("brand") or {}
    brief = payload.get("brief") or {}

    final_video = _latest_asset(
        assets,
        "video",
        predicate=lambda a: bool((a.get("metadata") or {}).get("final_promo")),
    )
    presenter_video = _latest_asset(assets, "presenter_video")
    image_asset = _latest_asset(assets, "image")
    audio_asset = _latest_asset(assets, "audio")

    presenter_meta = (presenter_video or {}).get("metadata") or {}
    presenter_is_publish_ready = presenter_publish_ready(presenter_meta)
    final_meta = (final_video or {}).get("metadata") or {}
    final_video_ready = bool(final_video and final_video.get("url"))
    slideshow_blocked = bool(
        str(final_meta.get("render_mode") or "") in {"ffmpeg_compat_stills", "browser_artwork_slideshow"}
        or final_meta.get("commercial_slideshow") is True
    )
    motion_blocked = not genuine_motion_certified(final_meta)
    captions_ok = bool(
        final_meta.get("captions_burned_in") is True
        or final_meta.get("subtitle_url")
        or final_meta.get("captions_sidecar_ready")
    )
    commercial_ready_candidate = bool(
        final_video_ready
        and not slideshow_blocked
        and not motion_blocked
        and captions_ok
        and str(final_video.get("url") or "").lower().endswith(".mp4")
    )
    offline_montage = str(final_meta.get("render_mode") or "") == "offline_montage_not_lipsync"
    walking_commercial = str(final_meta.get("render_mode") or "") in {
        "local_walking_commercial_15s",
        "local_walking_commercial_30s",
        "local_walking_commercial_60s",
        "local_walking_presenter_lipsync",
    }
    click, click_verified = _click_destination(project, final_meta)
    license_status = str(final_meta.get("license_status") or "").upper()
    if license_status not in {"GREEN", "AMBER", "RED"}:
        license_status = "RED"
    audio_ok = bool((audio_asset and audio_asset.get("url")) or final_meta.get("audio_present") is True)
    duration = final_meta.get("duration_seconds")
    duration_ok = _duration_band_ok(duration, project.get("duration_target"))
    lip_sync_ok = bool(final_meta.get("lip_sync") is True or final_meta.get("body_lipsync") is True)
    pipeline = final_meta.get("pipeline_verify") if isinstance(final_meta.get("pipeline_verify"), dict) else None
    # When prepare-only A/V verify ran, require sync + speech + AMICOR phonetic + captions.
    # Missing pipeline_verify stays soft (legacy assets) so older exports are not silently RED.
    pipeline_ok = True
    if pipeline is not None:
        pipeline_ok = bool(
            final_meta.get("pipeline_ok") is True
            or (
                pipeline.get("sync_ok")
                and pipeline.get("speech_complete")
                and pipeline.get("pronunciation_amicor_ok")
                and pipeline.get("captions_ok")
            )
        )
    commercial_ready_candidate = bool(commercial_ready_candidate and pipeline_ok and duration_ok)
    # Publishing stays closed unless media, a verified Nova click-through, and a GREEN license all exist.
    # An offline montage is a review file, not that approval.
    from app.core.nova.creative_studio.commercial_rights import customer_delivery_rights

    rights = customer_delivery_rights(final_meta)
    production_ready = bool(
        commercial_ready_candidate
        and (not presenter_video or presenter_is_publish_ready)
        and not offline_montage
        and click_verified
        and license_status == "GREEN"
        and audio_ok
        and pipeline_ok
        and rights["allowed"]
        and owner_visual_review_approved(final_meta)
        and full_body_walking_accepted(final_meta)
        and audible_narration_accepted(final_meta)
    )
    readiness = _montage_readiness(
        artifact_ok=bool(final_video_ready and not slideshow_blocked and str((final_video or {}).get("url") or "").lower().endswith(".mp4")),
        audio_ok=audio_ok,
        captions_burned=final_meta.get("captions_burned_in") is True,
        captions_ok=captions_ok,
        license_status=license_status,
        click_verified=click_verified,
        duration_ok=duration_ok,
        offline_montage=offline_montage,
        lip_sync_ok=lip_sync_ok,
        walking_commercial=walking_commercial,
        pipeline_ok=pipeline_ok,
    )

    package = {
        "export_kind": "nova_creative_studio_project_package",
        "external_publishing": False,
        "external_submission": False,
        "financial_execution": False,
        "project": project,
        "brief": brief,
        "brand": brand,
        "script": _first_content(assets, "script"),
        "captions": _first_content(assets, "caption"),
        "hashtags": _first_content(assets, "hashtags"),
        "storyboard": _first_content(assets, "storyboard"),
        "scenes": scenes,
        "prompts": [a for a in assets if a.get("kind") == "image_prompt"],
        "voiceover_copy": _first_content(assets, "voiceover"),
        "social_media_package": {
            "production_ready": production_ready,
            "commercial_complete": bool(production_ready and final_meta.get("commercial_complete") is True),
            "platform": project.get("platform"),
            "final_video": _asset_ref(final_video),
            "presenter_video": _asset_ref(presenter_video),
            "thumbnail_or_artwork": _asset_ref(image_asset),
            "voice_audio": _asset_ref(audio_asset),
            "caption_copy": _first_content(assets, "caption"),
            "hashtags": _first_content(assets, "hashtags"),
            "cta": brief.get("cta") or brand.get("preferred_cta") or "",
            "quality_notes": [
                "Final publishing remains owner-controlled.",
                "Presenter video must be marked publish_ready when one is included.",
                "Provider watermarks are never removed by Nova.",
                "Static still slideshows are never commercial-acceptance.",
                "Prefer motion MP4 with English voice continuity, captions, and a verified getamicor.com/nova-today click-through.",
                "TikTok and Instagram captions are not clickable. Use the profile Website field.",
            ],
            "commercial_ready_candidate": commercial_ready_candidate,
            "slideshow_blocked": slideshow_blocked,
            "genuine_motion_certified": genuine_motion_certified(final_meta),
            "motion_blocked": motion_blocked,
            "click_destination": click,
            "click_through_verified": click_verified,
            "readiness": readiness,
            "offline_montage": offline_montage,
        },
        "delivery_checklist": {
            "video_ready": final_video_ready,
            "motion_mp4_ready": commercial_ready_candidate,
            "presenter_ready": bool(not presenter_video or presenter_is_publish_ready),
            "caption_ready": bool(captions_ok or _first_content(assets, "caption")),
            "thumbnail_ready": bool(image_asset and image_asset.get("url")),
            "voice_ready": bool(audio_asset and audio_asset.get("url")),
            "brand_present": bool(brand),
            "not_static_slideshow": not slideshow_blocked,
        },
        "metadata": {
            "asset_count": len(assets),
            "scene_count": len(scenes),
            "status_note": "Package may include real provider media, but external publishing remains OFF until owner action.",
            "commercial_ready_candidate": commercial_ready_candidate,
        },
    }

    if fmt_norm == "json":
        body = json.dumps(package, indent=2, ensure_ascii=True)
        mime = "application/json"
    else:
        body = _to_markdown(package)
        mime = "text/markdown"

    return {
        "format": "json" if fmt_norm == "json" else "markdown",
        "mime_type": mime,
        "content": body,
        "package": package,
        "status": "GENERATED",
        "url": None,
    }



def _duration_band_ok(duration: Any, duration_target: Any) -> bool:
    """Accept 15±2, 30±2, or 60±2 second bands from project.duration_target (fallback 30)."""
    if not isinstance(duration, (int, float)) or isinstance(duration, bool):
        return False
    try:
        target = int(duration_target) if duration_target is not None else 30
    except (TypeError, ValueError):
        target = 30
    if target <= 20:
        band = 15
    elif target <= 45:
        band = 30
    else:
        band = 60
    seconds = float(duration)
    return (band - 2.0) <= seconds <= (band + 2.0)


def _click_destination(project: dict[str, Any], final_meta: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    prepared = replacement_pack(str(project.get("platform") or "TikTok"))
    stored = final_meta.get("click_destination")
    if isinstance(stored, dict):
        prepared.update({key: value for key, value in stored.items() if key != "connected_account_audit" or value})
    url = str(prepared.get("website_field_url") or "")
    classification = classify_destination(url)
    prepared["classification"] = classification
    http_status = prepared.get("http_status")
    verified = bool(
        classification == "first_party_nova"
        and isinstance(http_status, int)
        and not isinstance(http_status, bool)
        and 200 <= http_status < 300
        and prepared.get("verified") is True
    )
    prepared["verified"] = verified
    return prepared, verified


def _montage_readiness(
    *,
    artifact_ok: bool,
    audio_ok: bool,
    captions_burned: bool,
    captions_ok: bool,
    license_status: str,
    click_verified: bool,
    duration_ok: bool,
    offline_montage: bool,
    lip_sync_ok: bool = False,
    walking_commercial: bool = False,
    pipeline_ok: bool = True,
) -> dict[str, str]:
    captions = "GREEN" if captions_burned else ("AMBER" if captions_ok else "RED")
    if offline_montage or not artifact_ok:
        lip = "RED"
    elif lip_sync_ok and not walking_commercial:
        lip = "GREEN" if license_status == "GREEN" else "AMBER"
    else:
        lip = "AMBER"
    checks = {
        "artifact": "GREEN" if artifact_ok and duration_ok else ("AMBER" if artifact_ok else "RED"),
        "audio": "GREEN" if audio_ok else "RED",
        "captions": captions,
        "license": license_status,
        "click_through": "GREEN" if click_verified else "AMBER",
        "lip_sync_presenter": lip,
        "av_pipeline": "GREEN" if pipeline_ok else "RED",
        "public_publish": "HOLD",
    }
    scored = [checks[name] for name in ("artifact", "audio", "captions", "license", "click_through", "av_pipeline")]
    if all(item == "GREEN" for item in scored):
        checks["overall"] = "GREEN"
    elif checks["artifact"] == "RED" or checks["audio"] == "RED" or checks["captions"] == "RED" or checks["av_pipeline"] == "RED":
        checks["overall"] = "RED"
    else:
        checks["overall"] = "AMBER"
    return checks


def owner_visual_review_approved(metadata: dict[str, Any] | None) -> bool:
    """Owner visual approval is required. Failed or pending review stays closed."""
    meta = metadata or {}
    return str(meta.get("owner_visual_review") or "").strip().lower() == "approved"


def full_body_walking_accepted(metadata: dict[str, Any] | None) -> bool:
    """A chest-up talking head is not a full-body walking commercial."""
    meta = metadata or {}
    if meta.get("stationary_talking_head") is True:
        return False
    return meta.get("full_body_walking") is True


def audible_narration_accepted(metadata: dict[str, Any] | None) -> bool:
    """Silent clips and unheard narration cannot complete the commercial."""
    meta = metadata or {}
    return meta.get("audio_present") is True and meta.get("audible_narration") is True


def commercial_complete_allowed(metadata: dict[str, Any] | None) -> bool:
    """Commercial-complete requires certified motion, lip sync, and cleared narration.

    Free illustrated previews and GPL narration stay blocked.
    """
    meta = metadata or {}
    narration = meta.get("narration") if isinstance(meta.get("narration"), dict) else {}
    license_name = str(narration.get("license") or "")
    if "GPL" in license_name.upper():
        return False
    return (
        meta.get("pipeline") == "presenter_30s"
        and meta.get("presenter_used") is True
        and meta.get("presenter") is True
        and meta.get("lip_sync") is True
        and str(meta.get("render_mode") or "") not in STATIC_PREVIEW_RENDER_MODES
        and str(meta.get("quality_state") or "") == "OWNER_REVIEW_READY"
        and meta.get("visual_mode") == "provider_motion"
        and meta.get("illustrated_fallback") is False
        and meta.get("commercial_slideshow") is False
        and meta.get("preview_only") is not True
        and genuine_motion_certified(meta)
        and meta.get("true_ai_motion_synthesis") is True
        and str(meta.get("license_status") or "") == "GREEN"
        and meta.get("provider_clearance") is True
        and narration.get("engine") == "nova-neural"
        and license_name == "commercial-cleared"
        and customer_delivery_rights(meta)["allowed"]
        and owner_visual_review_approved(meta)
        and full_body_walking_accepted(meta)
        and audible_narration_accepted(meta)
    )


def providers_cleared(statuses: list[dict[str, Any]] | None) -> bool:
    """Paid providers are cleared only when every status is explicitly cleared."""
    rows = list(statuses or [])
    if not rows:
        return False
    return all(str(row.get("status") or "").lower() == "cleared" and row.get("configured") is True for row in rows)


def presenter_publish_ready(metadata: dict[str, Any] | None) -> bool:
    """PREVIEW_ONLY and watermarked provider output are never publish-ready."""
    meta = metadata or {}
    if meta.get("publish_ready") is not True:
        return False
    if meta.get("preview_only") is True:
        return False
    if str(meta.get("quality_state") or "").strip().upper() == "PREVIEW_ONLY":
        return False
    if meta.get("provider_watermark_preserved") is True:
        return False
    provider_result = meta.get("provider_result") or {}
    if not isinstance(provider_result, dict):
        provider_result = {}
    if provider_result.get("watermark_free") is False:
        return False
    if str(provider_result.get("quality_state") or "").strip().upper() == "PREVIEW_ONLY":
        return False
    return True


def _latest_asset(
    assets: list[dict[str, Any]],
    kind: str,
    *,
    predicate=None,
) -> dict[str, Any] | None:
    matches = [a for a in assets if a.get("kind") == kind]
    if predicate is not None:
        matches = [a for a in matches if predicate(a)]
    for asset in reversed(matches):
        if str(asset.get("status") or "").upper() == "GENERATED":
            return asset
    return matches[-1] if matches else None


def _asset_ref(asset: dict[str, Any] | None) -> dict[str, Any] | None:
    if not asset:
        return None
    metadata = asset.get("metadata") or {}
    return {
        "id": asset.get("id"),
        "title": asset.get("title"),
        "kind": asset.get("kind"),
        "status": asset.get("status"),
        "url": asset.get("url"),
        "quality_state": metadata.get("quality_state"),
        "publish_ready": presenter_publish_ready(metadata),
        "subtitle_url": metadata.get("subtitle_url"),
    }

def _first_content(assets: list[dict[str, Any]], kind: str) -> str:
    for asset in assets:
        if asset.get("kind") == kind:
            return str(asset.get("content") or "")
    return ""


def _to_markdown(package: dict[str, Any]) -> str:
    project = package.get("project") or {}
    lines = [
        f"# {project.get('title') or 'Creative Project'}",
        "",
        f"- Type: {project.get('project_type')}",
        f"- Platform: {project.get('platform')}",
        f"- Status: {project.get('status')}",
        "",
        "## Script",
        package.get("script") or "_none_",
        "",
        "## Captions",
        package.get("captions") or "_none_",
        "",
        "## Hashtags",
        package.get("hashtags") or "_none_",
        "",
        "## Storyboard",
        package.get("storyboard") or "_none_",
        "",
        "## Voiceover",
        package.get("voiceover_copy") or "_none_",
        "",
        "## Production package",
        f"- Production ready: {(package.get('social_media_package') or {}).get('production_ready')}",
        f"- Final video: {((package.get('social_media_package') or {}).get('final_video') or {}).get('url') or '_none_'}",
        f"- Presenter video: {((package.get('social_media_package') or {}).get('presenter_video') or {}).get('url') or '_none_'}",
        f"- Thumbnail/artwork: {((package.get('social_media_package') or {}).get('thumbnail_or_artwork') or {}).get('url') or '_none_'}",
        f"- Voice audio: {((package.get('social_media_package') or {}).get('voice_audio') or {}).get('url') or '_none_'}",
        f"- CTA: {(package.get('social_media_package') or {}).get('cta') or '_none_'}",
        "",
        "## Scenes",
    ]
    for scene in package.get("scenes") or []:
        lines.append(
            f"### {scene.get('index')}. {scene.get('heading')} ({scene.get('duration_seconds')}s)"
        )
        lines.append(scene.get("description") or "")
        lines.append(f"VO: {scene.get('voiceover_text') or ''}")
        lines.append(f"Visual: {scene.get('visual_prompt') or ''}")
        lines.append("")
    lines.append("## Safety")
    lines.append("External publishing: OFF. This export is for owner download only.")
    return "\n".join(lines)
