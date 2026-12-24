"""Creative Studio application service."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any

from app.core.nova.creative_studio.export import export_project_package, presenter_publish_ready
from app.core.nova.creative_studio.drama import ShortDramaMixin
from app.core.nova.creative_studio.media_runtime import (
    adaptive_encoder_headroom,
    memory_budget,
    run_encoder,
    serialized_media,
)
from app.core.nova.creative_studio.flags import creative_guardrails
from app.core.nova.creative_studio.generation import assemble_short_video, generate_content_pack
from app.core.nova.creative_studio.models import (
    DURATIONS,
    PLATFORMS,
    PROJECT_TYPES,
    BrandProfile,
    ContentBrief,
    CreativeAsset,
    CreativeProject,
    CreativeScene,
    GenerationJob,
    new_id,
)
from app.core.nova.creative_studio.providers import (
    CONFIG_REQUIRED,
    IMAGE_ASPECTS,
    image_provider,
    provider_statuses,
    video_provider,
    voice_provider,
    _creative_media_root_and_prefix,
    _resolve_creative_media_url,
)
from app.core.nova.creative_studio.safety import BLOCK, screen_creative_text
from app.core.nova.creative_studio.store import CreativeStudioStore, DbCreativeStudioStore, get_db_store, get_store


class CreativeStudioError(Exception):
    def __init__(self, code: str, message: str, *, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _repair_guided_demo_copy(text: str) -> str:
    """Repair legacy generated copy that accidentally spoke the UI label 'website guided demo'."""
    value = str(text or "").strip()
    if "website guided demo" not in value.lower():
        return value
    return (
        "Meet AMICOR Nova, your AI operations workspace for everyday business work. "
        "Busywork piles up fast for small business owners, and it steals focus from the work that matters. "
        "Nova helps organize requests, follow-ups, documents, and next steps, with drafts you can review first. "
        "Owner control stays with you while Nova prepares the work. "
        "Visit getamicor.com to explore AMICOR Nova."
    )


def _ensure_complete_spoken_sentences(text: str) -> str:
    """Keep narration from trailing into unfinished clauses before TTS."""
    value = " ".join(str(text or "").split()).strip()
    if not value:
        return value
    if value[-1] not in ".!?":
        value = value.rstrip(",:;—-") + "."
    return value


def _probe_media_duration_seconds(path: Path) -> float:
    """Best-effort media duration. Prefer walking helper, then system ffprobe/ffmpeg."""
    try:
        from app.core.nova.creative_studio.walking_presenter import probe_duration_seconds

        value = float(probe_duration_seconds(path) or 0.0)
        if value > 0:
            return value
    except Exception:
        pass
    import subprocess

    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if probe.returncode == 0 and probe.stdout.strip():
            return max(0.0, float(probe.stdout.strip()))
    except Exception:
        pass
    try:
        run = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        text = (run.stderr or "") + (run.stdout or "")
        if "Duration:" in text:
            stamp = text.split("Duration:", 1)[1].split(",", 1)[0].strip()
            hours, minutes, seconds = stamp.split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except Exception:
        pass
    return 0.0


def _mux_video_with_full_narration(
    *,
    ffmpeg: str,
    video_path: Path,
    audio_path: Path,
    muxed_path: Path,
) -> None:
    """Mux A/V so narration is never truncated by a shorter video track.

    Pads only the shorter stream up to the longer measured duration, then cuts
    with an explicit ``-t`` (not bare ``-shortest``, which cuts mid-sentence when
    video outruns audio).
    """
    video_seconds = _probe_media_duration_seconds(video_path)
    audio_seconds = _probe_media_duration_seconds(audio_path)
    # When probes fail, do NOT invent a 0.5s -t (that truncates speech). Pad video
    # generously and let -shortest stop at audio EOF so narration stays intact.
    probes_ok = video_seconds > 0.05 and audio_seconds > 0.05
    if probes_ok:
        target = max(video_seconds, audio_seconds)
        pad_video = max(0.0, target - video_seconds) + 0.05
        filter_complex = (
            f"[0:v]tpad=stop_mode=clone:stop_duration={pad_video:.3f}[v];"
            f"[1:a]apad,atrim=0:{target:.3f}[a]"
        )
        duration_args = ["-t", f"{target:.3f}"]
        map_audio = "[a]"
    else:
        filter_complex = "[0:v]tpad=stop_mode=clone:stop_duration=120[v];[1:a]anull[a]"
        duration_args = ["-shortest"]
        map_audio = "[a]"
        target = 0.0
    mux_cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-map",
        map_audio,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        *duration_args,
        "-movflags",
        "+faststart",
        str(muxed_path),
    ]
    # Prefer 128 MiB headroom; adapt down on tight hosts (no Render plan upgrade).
    mux_run = run_encoder(
        mux_cmd,
        timeout=180,
        required_headroom=adaptive_encoder_headroom(128 * 1024 * 1024),
    )
    if mux_run.returncode == 0 and muxed_path.is_file() and muxed_path.stat().st_size >= 1024:
        return
    # Fallback: if audio is shorter/equal, copy-mux and trim to audio (safe).
    # If audio is longer, fail rather than truncate speech with -shortest.
    if audio_seconds > 0 and video_seconds + 0.15 >= audio_seconds:
        fallback = [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-t",
            f"{audio_seconds:.3f}",
            "-movflags",
            "+faststart",
            str(muxed_path),
        ]
        mux_run = run_encoder(fallback, timeout=120, required_headroom=96 * 1024 * 1024)
        if mux_run.returncode == 0 and muxed_path.is_file() and muxed_path.stat().st_size >= 1024:
            return
    detail = (mux_run.stderr or mux_run.stdout or "")[-1800:]
    raise RuntimeError("audio mux failed: " + detail)


class CreativeStudioService(ShortDramaMixin):
    def __init__(self, store: CreativeStudioStore | DbCreativeStudioStore | None = None):
        self.store = store or get_store()

    def _build_local_scene_motion(
        self,
        *,
        source_image_url: str,
        platform: str,
        duration_seconds: int = 5,
    ) -> dict[str, Any]:
        try:
            source_path = _resolve_creative_media_url(source_image_url)
            if source_path is None or not source_path.is_file():
                return {
                    "status": "ERROR",
                    "message": "Nova local motion fallback could not load the generated source image.",
                    "url": None,
                    "asset_generated": False,
                    "provider": "nova_ffmpeg_fallback",
                }

            try:
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception as exc:
                return {
                    "status": "ERROR",
                    "message": f"Nova local motion fallback media engine is unavailable: {exc}",
                    "url": None,
                    "asset_generated": False,
                    "provider": "nova_ffmpeg_fallback",
                }

            vertical = str(platform or "").strip().lower() in {"tiktok", "instagram", "youtube shorts"}
            width, height = (720, 1280) if vertical else (1280, 720)
            duration = max(2, min(int(duration_seconds or 5), 10))
            output_dir, public_prefix = _creative_media_root_and_prefix()
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"nova-local-motion-{new_id('scene').split('_', 1)[-1]}.mp4"

            # Hold the still in place. Zoom/pan fallbacks shake the background and
            # must not be labeled as genuine motion.
            frames = duration * 25
            filter_expr = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},"
                "fps=25,format=yuv420p"
            )
            cmd = [
                ffmpeg, "-y", "-threads", "1", "-filter_threads", "1",
                "-loop", "1",
                "-i", str(source_path),
                "-vf", filter_expr,
                "-frames:v", str(frames),
                "-an",
                "-c:v", "libx264",
                "-threads", "1",
                "-preset", "veryfast", "-tune", "zerolatency", "-x264-params", "ref=1",
                "-crf", "23",
                "-movflags", "+faststart",
                str(output_path),
            ]
            run = run_encoder(cmd, timeout=120)
            if run.returncode != 0 or not output_path.is_file():
                detail = (run.stderr or run.stdout or "").strip().splitlines()
                tail = detail[-1] if detail else "unknown FFmpeg error"
                return {
                    "status": "ERROR",
                    "message": f"Nova local motion fallback could not create the scene video: {tail[:300]}",
                    "url": None,
                    "asset_generated": False,
                    "provider": "nova_ffmpeg_fallback",
                }

            return {
                "status": "GENERATED",
                "message": (
                    "Paid video credits were unavailable, so Nova created a static still-hold "
                    "preview. This is not genuine walking, lip sync, or AI motion."
                ),
                "url": public_prefix + "/" + output_path.name,
                "asset_generated": True,
                "provider": "nova_ffmpeg_fallback",
                "generation_mode": "local_image_motion_fallback",
                "generation_class": "static_still_hold_preview",
                "true_ai_motion_synthesis": False,
                "lip_sync": False,
                "preview_only": True,
                "background_stable": True,
                "full_body_walking": False,
                "duration_seconds": duration,
                "ratio": f"{width}:{height}",
            }
        except Exception as exc:
            return {
                "status": "ERROR",
                "message": f"Nova local motion fallback failed safely: {type(exc).__name__}: {exc}",
                "url": None,
                "asset_generated": False,
                "provider": "nova_ffmpeg_fallback",
            }


    def guardrails(self) -> dict[str, Any]:
        from app.core.nova.creative_studio.studio_checkout import checkout_readiness, public_pricing

        readiness = checkout_readiness()
        from app.core.nova.creative_studio.customer_commercial import commercial_license_blockers

        production_blockers = commercial_license_blockers()
        local_production_blockers: list[str] = []
        try:
            import sys

            repo_root = Path(__file__).resolve().parents[5]
            if str(repo_root) not in sys.path:
                sys.path.insert(0, str(repo_root))
            from commercial.production.readiness import production_blockers as local_blockers

            local_production_blockers = local_blockers()
        except Exception:
            local_production_blockers = ["Local production engine is not installed"]
        return {
            **creative_guardrails(),
            "providers": provider_statuses(),
            "project_types": list(PROJECT_TYPES),
            "platforms": list(PLATFORMS),
            "durations": list(DURATIONS),
            "image_aspects": list(IMAGE_ASPECTS),
            "studio_test_feature": {
                "walking_commercial_ready": not production_blockers,
                "commercial_production_ready": not production_blockers,
                "commercial_blockers": production_blockers,
                "local_production_ready": not local_production_blockers,
                "local_production_blockers": local_production_blockers,
                "pricing": public_pricing(),
                "checkout": readiness,
                "live_billing": bool(readiness.get("live_checkout_available")),
                "durable_orders": True,
                "webhook_configured": bool(readiness.get("stripe_webhook_configured")),
                "paid_providers_default_off": True,
                "publish_default_off": True,
                "sales_enabled": False,
                "approved_60s_commercial_unchanged": True,
            },
        }

    def black_history_month_2027_template(self) -> dict[str, Any]:
        from app.core.nova.creative_studio.bhm_2027 import black_history_month_project_template

        return black_history_month_project_template()

    def seed_black_history_month_2027(self, owner_id: str, project_id: str) -> dict[str, Any]:
        """Attach BHM 2027 skeleton to an existing durable project without wiping records."""
        from app.core.nova.creative_studio.bhm_2027 import seed_bhm_project_metadata

        project = self._project_or_404(owner_id, project_id)
        project.metadata = seed_bhm_project_metadata(project.metadata)
        project.updated_at = _now()
        self.store.save_project(project)
        template = (project.metadata or {}).get("black_history_month_2027") or {}
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="script",
            title="BHM 2027 production skeleton (internal — do not publish)",
            content=(
                f"{template.get('working_title')}\n\n"
                + "\n\n".join(
                    f"{beat.get('heading')}: {beat.get('voiceover')}"
                    for beat in (template.get("script_outline") or [])
                )
            ),
            status="GENERATED",
            metadata={
                "program": "black_history_month_2027",
                "publish": False,
                "external_publishing": False,
                "owner_approval_required_before_publish": True,
                "folder_structure": template.get("folder_structure"),
            },
            url=None,
        )
        return {
            "project": project.as_dict(),
            "template": template,
            "script_asset": asset.as_dict(),
            "publish": False,
            "external_publishing": False,
        }

    def _studio_db(self):
        return getattr(self.store, "db", None)

    def create_project(self, owner_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        project_type = str(payload.get("project_type") or "").strip()
        platform = str(payload.get("platform") or "generic").strip()
        if not title:
            raise CreativeStudioError("INVALID_INPUT", "title is required")
        if project_type not in PROJECT_TYPES:
            raise CreativeStudioError("UNSUPPORTED_PROJECT_TYPE", f"Unsupported project_type: {project_type}")
        if platform not in PLATFORMS:
            raise CreativeStudioError("INVALID_INPUT", f"Unsupported platform: {platform}")
        duration = payload.get("duration_target")
        if duration is not None:
            try:
                duration = int(duration)
            except (TypeError, ValueError) as exc:
                raise CreativeStudioError("INVALID_INPUT", "duration_target must be an integer") from exc
            if duration not in DURATIONS and project_type in {"short_video", "short_drama", "promo_video", "explainer"}:
                raise CreativeStudioError("INVALID_INPUT", f"duration_target must be one of {DURATIONS}")
        safety = screen_creative_text(title, payload.get("objective"), payload.get("audience"), payload.get("tone"))
        if safety["decision"] == BLOCK:
            raise CreativeStudioError("SAFETY_BLOCK", safety["message"], http_status=422)
        row = CreativeProject(
            id=new_id("cproj"),
            owner_id=owner_id,
            title=title,
            project_type=project_type,
            platform=platform,
            objective=str(payload.get("objective") or "").strip(),
            audience=str(payload.get("audience") or "").strip(),
            tone=str(payload.get("tone") or "").strip(),
            duration_target=duration,
            status="draft",
            brand_profile_id=payload.get("brand_profile_id"),
            metadata={"safety": safety},
        )
        self.store.save_project(row)
        return row.as_dict()

    def update_project(self, owner_id: str, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        row = self._project_or_404(owner_id, project_id)
        updates = dict(payload or {})

        if "project_type" in updates and updates["project_type"] is not None:
            project_type = str(updates["project_type"]).strip()
            if project_type not in PROJECT_TYPES:
                raise CreativeStudioError("UNSUPPORTED_PROJECT_TYPE", f"Unsupported project_type: {project_type}")
            row.project_type = project_type

        if "platform" in updates and updates["platform"] is not None:
            platform = str(updates["platform"]).strip()
            if platform not in PLATFORMS:
                raise CreativeStudioError("INVALID_INPUT", f"Unsupported platform: {platform}")
            row.platform = platform

        if "duration_target" in updates and updates["duration_target"] is not None:
            try:
                duration = int(updates["duration_target"])
            except (TypeError, ValueError) as exc:
                raise CreativeStudioError("INVALID_INPUT", "duration_target must be an integer") from exc
            if duration not in DURATIONS and row.project_type in {"short_video", "short_drama", "promo_video", "explainer"}:
                raise CreativeStudioError("INVALID_INPUT", f"duration_target must be one of {DURATIONS}")
            row.duration_target = duration

        for field in ("title", "objective", "audience", "tone", "brand_profile_id"):
            if field in updates and updates[field] is not None:
                value = updates[field]
                setattr(row, field, str(value).strip() if isinstance(value, str) else value)

        production_keys = {
            "presenter_mode",
            "motion_style",
            "framing",
            "output_preset",
            "voice",
            "image_aspect",
            "captions",
        }
        metadata = dict(row.metadata or {})
        production = dict(metadata.get("production_settings") or {})
        for key in production_keys:
            if key in updates and updates[key] is not None:
                production[key] = updates[key]
        if production:
            metadata["production_settings"] = production
        row.metadata = metadata
        row.updated_at = _now()
        saved = self.store.save_project(row)
        return {
            "status": "UPDATED",
            "message": "Creative Studio project settings updated.",
            "project": saved.as_dict(),
        }

    def attach_brand_to_project(self, owner_id: str, project_id: str, brand_id: str) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        brand = self.store.get_brand(brand_id, owner_id)
        if brand is None:
            raise CreativeStudioError("NOT_FOUND", "Brand profile not found", http_status=404)
        project.brand_profile_id = brand.id
        project.updated_at = _now()
        saved = self.store.save_project(project)
        return {
            "status": "UPDATED",
            "message": "Brand profile attached to active project.",
            "project": saved.as_dict(),
            "brand": brand.as_dict(),
        }

    def list_projects(self, owner_id: str) -> list[dict[str, Any]]:
        return [p.as_dict() for p in self.store.list_projects(owner_id)]

    def get_project(self, owner_id: str, project_id: str) -> dict[str, Any]:
        row = self.store.get_project(project_id, owner_id)
        if row is None:
            raise CreativeStudioError("NOT_FOUND", "Project not found", http_status=404)

        def asset_payload(asset: CreativeAsset) -> dict[str, Any]:
            payload = asset.as_dict()
            if asset.url and asset.kind in {"image", "video", "audio"}:
                local_path = _resolve_creative_media_url(asset.url)
                if local_path is not None:
                    payload["media_available"] = local_path.is_file()
                else:
                    payload["media_available"] = str(asset.url).startswith(("http://", "https://"))
            else:
                payload["media_available"] = None
            return payload

        return {
            "project": row.as_dict(),
            "assets": [asset_payload(a) for a in self.store.list_assets(project_id, owner_id)],
            "scenes": [s.as_dict() for s in self.store.list_scenes(project_id, owner_id)],
            "jobs": [j.as_dict() for j in self.store.list_jobs(project_id, owner_id)],
            "brief": (
                self.store.get_brief(row.brief_id, owner_id).as_dict()
                if row.brief_id and self.store.get_brief(row.brief_id, owner_id)
                else None
            ),
            "brand": (
                self.store.get_brand(row.brand_profile_id, owner_id).as_dict()
                if row.brand_profile_id and self.store.get_brand(row.brand_profile_id, owner_id)
                else None
            ),
        }

    def create_brand(self, owner_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("business_name") or "").strip()
        if not name:
            raise CreativeStudioError("INVALID_INPUT", "business_name is required")
        # Reject secret-like fields
        blob = " ".join(str(payload.get(k) or "") for k in payload)
        if any(tok in blob.lower() for tok in ("api_key", "password", "secret", "ssn", "ein", "routing")):
            raise CreativeStudioError("INVALID_INPUT", "Brand profile cannot store secrets or credentials", http_status=422)
        row = BrandProfile(
            id=new_id("cbrand"),
            owner_id=owner_id,
            business_name=name,
            logo_reference=str(payload.get("logo_reference") or "").strip(),
            tagline=str(payload.get("tagline") or "").strip(),
            tone=str(payload.get("tone") or "").strip(),
            target_audience=str(payload.get("target_audience") or "").strip(),
            preferred_cta=str(payload.get("preferred_cta") or "").strip(),
            brand_description=str(payload.get("brand_description") or "").strip(),
            prohibited_claims=list(payload.get("prohibited_claims") or []),
            preferred_platforms=list(payload.get("preferred_platforms") or []),
        )
        self.store.save_brand(row)
        return row.as_dict()

    def list_brands(self, owner_id: str) -> list[dict[str, Any]]:
        return [b.as_dict() for b in self.store.list_brands(owner_id)]

    def create_brief(self, owner_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        topic = str(payload.get("topic") or "").strip()
        if not topic:
            raise CreativeStudioError("INVALID_INPUT", "topic is required")
        project_id = payload.get("project_id")
        if project_id and self.store.get_project(str(project_id), owner_id) is None:
            raise CreativeStudioError("NOT_FOUND", "Project not found", http_status=404)
        safety = screen_creative_text(topic, payload.get("audience"), payload.get("cta"), payload.get("objective"))
        if safety["decision"] == BLOCK:
            raise CreativeStudioError("SAFETY_BLOCK", safety["message"], http_status=422)
        row = ContentBrief(
            id=new_id("cbrief"),
            owner_id=owner_id,
            project_id=str(project_id) if project_id else None,
            topic=topic,
            audience=str(payload.get("audience") or "").strip(),
            objective=str(payload.get("objective") or "").strip(),
            tone=str(payload.get("tone") or "").strip(),
            cta=str(payload.get("cta") or "").strip(),
            style=str(payload.get("style") or "").strip(),
            key_points=list(payload.get("key_points") or []),
            duration_target=payload.get("duration_target"),
            platform=str(payload.get("platform") or "generic").strip(),
        )
        self.store.save_brief(row)
        if row.project_id:
            project = self.store.get_project(row.project_id, owner_id)
            if project:
                project.brief_id = row.id
                project.updated_at = _now()
                self.store.save_project(project)
        return {**row.as_dict(), "safety": safety}

    def import_growth_director_plan(
        self,
        owner_id: str,
        bridge_package: dict[str, Any],
        *,
        project_id: str | None = None,
        import_mode: str | None = None,
    ) -> dict[str, Any]:
        """Import a prepare-only Growth bridge package into Creative Studio.

        Creates/updates draft project + brief + PLANNING_ONLY scenes/assets.
        Never starts provider jobs, Stripe, or outreach.
        """
        from app.core.nova.creative_studio.growth_director_import import (
            GrowthDirectorImportError,
            map_brief_payload,
            map_project_payload,
            map_storyboard_hints,
            validate_growth_bridge_package,
        )

        try:
            package = validate_growth_bridge_package(bridge_package)
        except GrowthDirectorImportError as exc:
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc

        brief_payload = map_brief_payload(package)
        project_payload = map_project_payload(package, brief_payload)
        growth_meta = project_payload.pop("metadata_growth_bridge", {})
        mode = str(
            import_mode
            or ((package.get("director_import") or {}) if isinstance(package.get("director_import"), dict) else {}).get(
                "recommended_mode"
            )
            or "guided_studio"
        ).strip() or "guided_studio"

        if project_id:
            project = self._project_or_404(owner_id, project_id)
            if str(project.status or "").lower() not in {"draft", "growth_imported", ""}:
                raise CreativeStudioError(
                    "PROJECT_NOT_IMPORTABLE",
                    "Growth import only targets draft projects",
                    http_status=409,
                )
            # Re-import refreshes mapped project fields (title/objective/platform/etc).
            for key in (
                "title",
                "project_type",
                "platform",
                "objective",
                "audience",
                "tone",
                "duration_target",
            ):
                if key in project_payload and project_payload[key] is not None:
                    setattr(project, key, project_payload[key])
            project_dict = project.as_dict()
        else:
            project_dict = self.create_project(owner_id, project_payload)
            project = self._project_or_404(owner_id, project_dict["id"])

        metadata = dict(project.metadata or {})
        metadata["growth_bridge"] = growth_meta
        metadata["import_mode"] = mode
        project.metadata = metadata
        project.status = "growth_imported"
        project.updated_at = _now()
        self.store.save_project(project)

        brief_payload["project_id"] = project.id
        brief = self.create_brief(owner_id, brief_payload)

        scenes_raw = map_storyboard_hints(package)
        self.store.delete_scenes(project.id, owner_id)
        # Drop prior Growth planning assets so re-import does not duplicate them.
        prior_planning_ids = {
            asset.id
            for asset in self.store.list_assets(project.id, owner_id)
            if asset.kind in {"storyboard", "script", "caption"}
            and str((asset.metadata or {}).get("source") or "") == "growth_bridge"
        }
        if prior_planning_ids:
            self.store.delete_assets_by_ids(project.id, owner_id, prior_planning_ids)
        saved_scenes = []
        for raw in scenes_raw:
            scene = CreativeScene(
                id=new_id("cscene"),
                project_id=project.id,
                owner_id=owner_id,
                index=int(raw["index"]),
                heading=raw["heading"],
                description=raw["description"],
                visual_prompt=raw["visual_prompt"],
                voiceover_text=raw["voiceover_text"],
                subtitle_text=raw["subtitle_text"],
                duration_seconds=float(raw["duration_seconds"]),
                transition_note=raw.get("transition_note") or "",
                music_mood_note=raw.get("music_mood_note") or "",
                status="PLANNING_ONLY",
            )
            saved_scenes.append(self.store.save_scene(scene))

        captions = package.get("captions") if isinstance(package.get("captions"), dict) else {}
        storyboard_text = "\n\n".join(
            f"{s.index}. {s.heading} ({s.duration_seconds}s)\n{s.description}\nVisual: {s.visual_prompt}"
            for s in saved_scenes
        ) or "Growth storyboard pending owner review."
        script_text = "\n\n".join(s.voiceover_text for s in saved_scenes if s.voiceover_text) or brief_payload["topic"]
        assets = [
            self._save_text_asset(
                owner_id=owner_id,
                project_id=project.id,
                kind="storyboard",
                title="Growth storyboard (planning)",
                content=storyboard_text,
                status="PLANNING_ONLY",
                metadata={"source": "growth_bridge", "import_mode": mode},
            ),
            self._save_text_asset(
                owner_id=owner_id,
                project_id=project.id,
                kind="script",
                title="Growth script (planning)",
                content=script_text,
                status="PLANNING_ONLY",
                metadata={"source": "growth_bridge", "import_mode": mode},
            ),
            self._save_text_asset(
                owner_id=owner_id,
                project_id=project.id,
                kind="caption",
                title="Growth captions (planning)",
                content=str(captions.get("short") or captions.get("long") or "").strip() or brief_payload.get("cta") or "",
                status="PLANNING_ONLY",
                metadata={
                    "source": "growth_bridge",
                    "burn_in_authorized": False,
                    "long": captions.get("long"),
                    "subtitle_lines": captions.get("subtitle_lines"),
                },
            ),
        ]

        source = package.get("source") if isinstance(package.get("source"), dict) else {}
        detail = self.get_project(owner_id, project.id)
        return {
            "status": "IMPORTED_PREPARE_ONLY",
            "compatible_with": "nova_ai_creative_director",
            "import_endpoint": "/api/nova/creative/director/growth-plan",
            "import_mode": mode,
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "publication_authorized": False,
            "billing_authorized": False,
            "stripe_mode": str(package.get("stripe_mode") or "TEST"),
            "project": detail.get("project") if isinstance(detail, dict) else project.as_dict(),
            "brief": brief,
            "scenes": [s.as_dict() for s in saved_scenes],
            "assets": [a.as_dict() for a in assets],
            "growth_source": {
                "offer_id": source.get("offer_id"),
                "site_url": source.get("site_url"),
                "generated_at": package.get("generated_at"),
            },
            "jobs": [],
            "message": (
                "Growth commercial plan imported for owner review. "
                "No providers or billing were invoked."
            ),
        }

    def import_central_assignment(
        self,
        owner_id: str,
        package: dict[str, Any],
        *,
        project_id: str | None = None,
        import_mode: str | None = None,
    ) -> dict[str, Any]:
        """Import a prepare-only Central assignment into Creative Studio.

        Validates Central gates, maps to the Growth bridge shape, then reuses
        import_growth_director_plan. Never starts provider jobs or LIVE billing.
        """
        from app.core.nova.creative_studio.central_assignment_import import (
            CentralAssignmentImportError,
            to_growth_bridge_package,
            validate_central_assignment_package,
        )

        try:
            validated = validate_central_assignment_package(package)
        except CentralAssignmentImportError as exc:
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc

        assignment_id = str(validated.get("assignment_id") or "").strip()
        growth_package = to_growth_bridge_package(validated)
        result = self.import_growth_director_plan(
            owner_id,
            growth_package,
            project_id=project_id,
            import_mode=import_mode,
        )
        project_payload = result.get("project") if isinstance(result.get("project"), dict) else {}
        imported_project_id = str(project_payload.get("id") or project_id or "").strip()
        if imported_project_id:
            project = self._project_or_404(owner_id, imported_project_id)
            metadata = dict(project.metadata or {})
            metadata["central_assignment_id"] = assignment_id
            metadata["central_assignment"] = {
                "assignment_id": assignment_id,
                "status": validated.get("status"),
                "mode": "PREPARE_ONLY",
            }
            project.metadata = metadata
            project.updated_at = _now()
            self.store.save_project(project)
            detail = self.get_project(owner_id, project.id)
            if isinstance(detail, dict) and detail.get("project"):
                result["project"] = detail["project"]
            else:
                result["project"] = project.as_dict()

        result["status"] = "IMPORTED_PREPARE_ONLY"
        result["assignment_id"] = assignment_id
        result["import_endpoint"] = "/api/nova/creative/director/central-assignment"
        result["jobs"] = []
        result["paid_generation_authorized"] = False
        result["provider_submission_authorized"] = False
        result["publication_authorized"] = False
        result["message"] = (
            "Central assignment imported for owner review. "
            "No providers or billing were invoked."
        )
        return result

    def _project_or_404(self, owner_id: str, project_id: str) -> CreativeProject:
        row = self.store.get_project(project_id, owner_id)
        if row is None:
            raise CreativeStudioError("NOT_FOUND", "Project not found", http_status=404)
        return row

    def _brand_for(self, owner_id: str, project: CreativeProject) -> BrandProfile | None:
        if not project.brand_profile_id:
            return None
        return self.store.get_brand(project.brand_profile_id, owner_id)

    def _brief_for(self, owner_id: str, project: CreativeProject) -> ContentBrief | None:
        if not project.brief_id:
            return None
        return self.store.get_brief(project.brief_id, owner_id)

    def _start_job(self, owner_id: str, project_id: str, kind: str) -> GenerationJob:
        job = GenerationJob(
            id=new_id("cjob"),
            project_id=project_id,
            owner_id=owner_id,
            kind=kind,
            status="RUNNING",
        )
        return self.store.save_job(job)

    def _progress_job(self, job: GenerationJob, *, progress: float, message: str) -> GenerationJob:
        """Persist accurate progress text while a durable generation job is running."""
        pct = max(0, min(100, int(round(float(progress) * 100))))
        job.status = "RUNNING"
        job.message = f"[{pct}%] {message}"
        job.updated_at = _now()
        return self.store.save_job(job)


    def _finish_job(self, job: GenerationJob, *, status: str, message: str, asset_ids: list[str], provider: str | None = None) -> GenerationJob:
        job.status = status
        job.message = message
        job.result_asset_ids = asset_ids
        job.provider = provider
        job.updated_at = _now()
        return self.store.save_job(job)

    def _save_text_asset(
        self,
        *,
        owner_id: str,
        project_id: str,
        kind: str,
        title: str,
        content: str,
        status: str = "GENERATED",
        metadata: dict[str, Any] | None = None,
        url: str | None = None,
    ) -> CreativeAsset:
        asset = CreativeAsset(
            id=new_id("casset"),
            project_id=project_id,
            owner_id=owner_id,
            kind=kind,
            title=title,
            content=content,
            status=status,
            url=url,
            metadata=metadata or {},
        )
        return self.store.save_asset(asset)

    def generate_script(self, owner_id: str, project_id: str) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        if project.project_type == "short_drama":
            raise CreativeStudioError("USE_DRAMA_PLANNER", "Use the Short drama cast and dialogue planner for this project.", http_status=422)
        brief = self._brief_for(owner_id, project)
        brand = self._brand_for(owner_id, project)
        topic = (brief.topic if brief else project.title)
        safety = screen_creative_text(topic, project.objective, project.audience)
        if safety["decision"] == BLOCK:
            raise CreativeStudioError("SAFETY_BLOCK", safety["message"], http_status=422)
        job = self._start_job(owner_id, project_id, "script")
        pack = generate_content_pack(
            topic=topic,
            audience=(brief.audience if brief and brief.audience else project.audience),
            objective=(brief.objective if brief and brief.objective else project.objective),
            tone=(brief.tone if brief and brief.tone else project.tone) or (brand.tone if brand else "clear"),
            platform=project.platform,
            cta=(brief.cta if brief and brief.cta else (brand.preferred_cta if brand else "Learn more.")),
            duration_target=project.duration_target,
            brand_name=brand.business_name if brand else "AMICOR",
            brand_tagline=brand.tagline if brand else "",
        )
        assets = [
            self._save_text_asset(owner_id=owner_id, project_id=project_id, kind="script", title="Short script", content=pack["short_script"], metadata={"hook": pack["hook"], "title": pack["title"]}),
            self._save_text_asset(owner_id=owner_id, project_id=project_id, kind="voiceover", title="Voiceover script", content=pack["voiceover_script"]),
            self._save_text_asset(owner_id=owner_id, project_id=project_id, kind="subtitle", title="Subtitle text", content=pack["subtitle_caption_text"]),
        ]
        project.status = "scripted"
        project.updated_at = _now()
        self.store.save_project(project)
        self._finish_job(job, status="GENERATED", message="Script package generated (text only).", asset_ids=[a.id for a in assets])
        return {"job": job.as_dict(), "pack": pack, "assets": [a.as_dict() for a in assets], "safety": safety}

    def generate_caption(self, owner_id: str, project_id: str) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        if project.project_type == "short_drama":
            return self.generate_drama_caption(owner_id, project_id)
        brief = self._brief_for(owner_id, project)
        brand = self._brand_for(owner_id, project)
        topic = (brief.topic if brief else project.title)
        job = self._start_job(owner_id, project_id, "caption")
        pack = generate_content_pack(
            topic=topic,
            audience=project.audience or (brief.audience if brief else ""),
            objective=project.objective or (brief.objective if brief else ""),
            tone=project.tone or (brand.tone if brand else "clear"),
            platform=project.platform,
            cta=(brief.cta if brief and brief.cta else (brand.preferred_cta if brand else "Learn more.")),
            duration_target=project.duration_target,
            brand_name=brand.business_name if brand else "AMICOR",
            brand_tagline=brand.tagline if brand else "",
        )
        assets = [
            self._save_text_asset(owner_id=owner_id, project_id=project_id, kind="caption", title="Long caption", content=pack["long_caption"]),
            self._save_text_asset(owner_id=owner_id, project_id=project_id, kind="caption", title="Short caption", content=pack["short_caption"], metadata={"variant": "short"}),
            self._save_text_asset(owner_id=owner_id, project_id=project_id, kind="hashtags", title="Hashtags", content=" ".join(pack["hashtags"])),
        ]
        self._finish_job(job, status="GENERATED", message="Captions and hashtags generated.", asset_ids=[a.id for a in assets])
        return {"job": job.as_dict(), "pack": pack, "assets": [a.as_dict() for a in assets]}

    def generate_storyboard(
        self,
        owner_id: str,
        project_id: str,
        *,
        visual_style: str | None = None,
        character: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        if project.project_type == "short_drama":
            raise CreativeStudioError("USE_DRAMA_PLANNER", "Use the Short drama cast and dialogue planner for this project.", http_status=422)
        brief = self._brief_for(owner_id, project)
        brand = self._brand_for(owner_id, project)
        duration = int(project.duration_target or 30)
        if duration not in DURATIONS:
            duration = 30
        job = self._start_job(owner_id, project_id, "storyboard")
        customer_script = self._customer_script_text(owner_id, project_id)
        brief_topic = brief.topic if brief else project.title
        brief_cta = brief.cta if brief and brief.cta else (brand.preferred_cta if brand else "Learn more.")
        if customer_script:
            from app.core.nova.creative_studio.customer_commercial import storyboard_from_customer_script

            assembly = storyboard_from_customer_script(
                customer_script,
                brief_topic=brief_topic or "",
                brief_cta=brief_cta or "",
                duration_seconds=duration,
                audience=project.audience or (brief.audience if brief else "general audience"),
                project_type=str(project.project_type or ""),
                platform=str(project.platform or ""),
                style=(brief.style if brief and brief.style else "clean social"),
                tone=project.tone or (brand.tone if brand else "clear"),
            )
        else:
            assembly = assemble_short_video(
                topic=brief_topic,
                audience=project.audience or (brief.audience if brief else "general audience"),
                platform=project.platform,
                duration_target=duration,
                style=(brief.style if brief and brief.style else "clean social"),
                tone=project.tone or (brand.tone if brand else "clear"),
                cta=brief_cta,
                brand_name=brand.business_name if brand else "AMICOR",
            )
        # Replace scenes
        self.store.delete_scenes(project_id, owner_id)
        saved_scenes = []
        for raw in assembly["scenes"]:
            scene = CreativeScene(
                id=new_id("cscene"),
                project_id=project_id,
                owner_id=owner_id,
                index=int(raw["index"]),
                heading=raw["heading"],
                description=raw["description"],
                visual_prompt=raw["visual_prompt"],
                voiceover_text=raw["voiceover_text"],
                subtitle_text=raw["subtitle_text"],
                duration_seconds=float(raw["duration_seconds"]),
                transition_note=raw.get("transition_note") or "",
                music_mood_note=raw.get("music_mood_note") or "",
            )
            saved_scenes.append(self.store.save_scene(scene))
        if visual_style or character:
            from app.core.nova.creative_studio.visual_production import lock_storyboard_scenes, normalize_visual_style

            try:
                locked_style = normalize_visual_style(
                    visual_style or (brief.style if brief and brief.style else "photorealistic")
                )
            except ValueError:
                locked_style = "photorealistic"
            lock_storyboard_scenes(
                saved_scenes,
                visual_style=locked_style,
                character=character,
            )
            for scene in saved_scenes:
                self.store.save_scene(scene)
        storyboard_text = "\n\n".join(
            f"{s.index}. {s.heading} ({s.duration_seconds}s)\n{s.description}\nVisual: {s.visual_prompt}"
            for s in saved_scenes
        )
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="storyboard",
            title="Storyboard",
            content=storyboard_text,
            metadata={"full_script": assembly["full_script"], "final_cta": assembly["final_cta"]},
        )
        # Keep a customer script intact. Only save a generated script when none exists.
        script_asset = None
        if not customer_script:
            script_asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="script",
                title="Short video full script",
                content=assembly["full_script"],
            )
        project.status = "storyboarded"
        project.updated_at = _now()
        self.store.save_project(project)
        self._finish_job(
            job,
            status="GENERATED",
            message="Storyboard and scenes generated. No video file produced.",
            asset_ids=[asset.id] + ([script_asset.id] if script_asset else []),
        )
        assets = [asset.as_dict()]
        if script_asset:
            assets.append(script_asset.as_dict())
        return {
            "job": job.as_dict(),
            "assembly": assembly,
            "scenes": [s.as_dict() for s in saved_scenes],
            "assets": assets,
            "script_source": assembly.get("script_source") or "generated_brief",
        }

    def generate_image_prompt(
        self,
        owner_id: str,
        project_id: str,
        *,
        aspect_ratio: str = "1:1",
        visual_style: str | None = None,
        character: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.visual_production import apply_style_and_identity, normalize_visual_style

        project = self._project_or_404(owner_id, project_id)
        if aspect_ratio not in IMAGE_ASPECTS:
            raise CreativeStudioError("INVALID_INPUT", f"aspect_ratio must be one of {IMAGE_ASPECTS}")
        brief = self._brief_for(owner_id, project)
        brand = self._brand_for(owner_id, project)
        try:
            style = normalize_visual_style(visual_style or (brief.style if brief and brief.style else "photorealistic"))
        except ValueError:
            style = "photorealistic"
        job = self._start_job(owner_id, project_id, "image_prompt")
        pack = generate_content_pack(
            topic=(brief.topic if brief else project.title),
            audience=project.audience,
            objective=project.objective,
            tone=project.tone or (brand.tone if brand else "clear"),
            platform=project.platform,
            cta=(brief.cta if brief and brief.cta else "Learn more."),
            brand_name=brand.business_name if brand else "AMICOR",
        )
        prompt = apply_style_and_identity(
            f"{pack['image_prompt']} Aspect ratio {aspect_ratio}.",
            visual_style=style,
            character=character,
        )
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="image_prompt",
            title=f"Image prompt ({aspect_ratio}, {style})",
            content=prompt,
            status="GENERATED",
            metadata={
                "aspect_ratio": aspect_ratio,
                "visual_style": style,
                "identity_key": (character or {}).get("identity_key"),
                "media_generated": False,
                "genuine_generation": False,
            },
            url=None,
        )
        self._finish_job(job, status="GENERATED", message="Image prompt generated. No image file produced.", asset_ids=[asset.id])
        return {"job": job.as_dict(), "asset": asset.as_dict(), "aspect_ratio": aspect_ratio, "url": None}

    @serialized_media
    def request_image_generation(
        self,
        owner_id: str,
        project_id: str,
        *,
        aspect_ratio: str = "1:1",
        prompt: str | None = None,
        visual_style: str | None = None,
        character: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.visual_production import apply_style_and_identity, normalize_visual_style

        project = self._project_or_404(owner_id, project_id)
        if aspect_ratio not in IMAGE_ASPECTS:
            raise CreativeStudioError("INVALID_INPUT", f"aspect_ratio must be one of {IMAGE_ASPECTS}")
        try:
            style = normalize_visual_style(visual_style) if visual_style else None
        except ValueError as exc:
            raise CreativeStudioError("INVALID_INPUT", str(exc), http_status=422) from exc
        job = self._start_job(owner_id, project_id, "image")
        if not prompt:
            generated = self.generate_image_prompt(
                owner_id,
                project_id,
                aspect_ratio=aspect_ratio,
                visual_style=style,
                character=character,
            )
            prompt = generated["asset"]["content"]
        elif style:
            prompt = apply_style_and_identity(prompt, visual_style=style, character=character)
        # Provider generate() fails closed when credentials or live flags are OFF.
        result = image_provider().generate(prompt=prompt, aspect_ratio=aspect_ratio)
        status = result.get("status") or CONFIG_REQUIRED
        generated_url = str(result.get("url") or "").strip() or None if result.get("asset_generated") else None
        genuine = bool(result.get("asset_generated")) and bool(generated_url)
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="image",
            title="Image generation result",
            content=prompt or "",
            status="PROVIDER_CONFIG_REQUIRED" if status == CONFIG_REQUIRED else status,
            metadata={
                "provider_result": {k: v for k, v in result.items() if k != "url"},
                "aspect_ratio": aspect_ratio,
                "visual_style": style,
                "identity_key": (character or {}).get("identity_key"),
                "genuine_generation": genuine,
                "preview_only": not genuine,
            },
            url=generated_url,
        )
        self._finish_job(
            job,
            status=status,
            message=str(result.get("message") or status),
            asset_ids=[asset.id],
            provider=image_provider().provider_id,
        )
        return {
            "job": job.as_dict(),
            "asset": asset.as_dict(),
            "provider": result,
            "url": generated_url,
            "genuine_generation": genuine,
            "preview_only": not genuine,
        }

    @serialized_media
    def request_image_edit(
        self,
        owner_id: str,
        project_id: str,
        *,
        source_asset_id: str,
        prompt: str,
        aspect_ratio: str = "1:1",
        mode: str = "edit",
    ) -> dict[str, Any]:
        """Owner-gated image edit/restore using the existing OpenAI image credential."""
        self._project_or_404(owner_id, project_id)
        if aspect_ratio not in IMAGE_ASPECTS:
            raise CreativeStudioError("INVALID_INPUT", f"aspect_ratio must be one of {IMAGE_ASPECTS}")
        mode_norm = str(mode or "edit").strip().lower()
        allowed_modes = {
            "edit",
            "restore",
            "enhance",
            "background_remove",
            "background_replace",
            "object_correct",
        }
        if mode_norm not in allowed_modes:
            raise CreativeStudioError(
                "INVALID_INPUT",
                "mode must be edit, restore, enhance, background_remove, background_replace, or object_correct",
            )
        source = next(
            (row for row in self.store.list_assets(project_id, owner_id) if row.id == source_asset_id),
            None,
        )
        if source is None or source.kind != "image":
            raise CreativeStudioError("NOT_FOUND", "Source image asset not found", http_status=404)
        source_url = str(source.url or "").strip()
        if source_url.lower().startswith(("http://", "https://")):
            raise CreativeStudioError(
                "MEDIA_UNAVAILABLE",
                "Edit/restore requires a Studio-hosted image file. Remote provider URLs are not editable here; regenerate or download into Studio media first.",
                http_status=422,
            )
        _source_asset, path = self._owned_contained_media(
            owner_id,
            project_id,
            source_asset_id,
            expect_suffixes={".png", ".jpg", ".jpeg", ".webp"},
            max_bytes=20 * 1024 * 1024,
        )
        job = self._start_job(owner_id, project_id, "image")
        provider = image_provider()
        edit_fn = getattr(provider, "edit", None)
        if not callable(edit_fn):
            result = {
                "status": CONFIG_REQUIRED,
                "message": "Configured image provider does not support edit/restore yet.",
                "asset_generated": False,
                "url": None,
                "mode": mode_norm,
            }
        else:
            result = edit_fn(
                image_path=path,
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                mode=mode_norm,
            )
        status = result.get("status") or CONFIG_REQUIRED
        generated_url = str(result.get("url") or "").strip() or None if result.get("asset_generated") else None
        mode_titles = {
            "restore": "Photo restoration result",
            "enhance": "Image enhance result",
            "background_remove": "Background remove result",
            "background_replace": "Background replace result",
            "object_correct": "Object correction result",
        }
        title = mode_titles.get(mode_norm, "Image edit result")
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="image",
            title=title,
            content=prompt or "",
            status="PROVIDER_CONFIG_REQUIRED" if status == CONFIG_REQUIRED else status,
            metadata={
                "provider_result": {k: v for k, v in result.items() if k != "url"},
                "aspect_ratio": aspect_ratio,
                "source_asset_id": source_asset_id,
                "edit_mode": mode_norm,
            },
            url=generated_url,
        )
        self._finish_job(
            job,
            status=status,
            message=str(result.get("message") or status),
            asset_ids=[asset.id],
            provider=getattr(provider, "provider_id", "image"),
        )
        return {"job": job.as_dict(), "asset": asset.as_dict(), "provider": result, "url": generated_url}

    def clear_failed_video_assets(self, owner_id: str, project_id: str) -> dict[str, Any]:
        self._project_or_404(owner_id, project_id)
        deleted = self.store.delete_failed_video_assets(project_id, owner_id)
        return {"project_id": project_id, "deleted": deleted, "status": "CLEANED"}


    def reset_project_media(self, owner_id: str, project_id: str) -> dict[str, Any]:
        self._project_or_404(owner_id, project_id)
        removable_kinds = {"image_prompt", "image", "video", "audio", "presenter_video"}
        rows = self.store.delete_assets_by_kinds(project_id, owner_id, removable_kinds)

        removed_files = 0
        for asset in rows:
            if not asset.url:
                continue
            path = _resolve_creative_media_url(asset.url)
            if path is None or not path.is_file():
                continue
            try:
                path.unlink()
                removed_files += 1
            except OSError:
                pass

        return {
            "project_id": project_id,
            "status": "MEDIA_RESET",
            "deleted_asset_records": len(rows),
            "deleted_media_files": removed_files,
            "preserved": ["script", "voiceover", "subtitle", "caption", "hashtags", "storyboard"],
        }

    def clear_legacy_preview_videos(self, owner_id: str, project_id: str) -> dict[str, Any]:
        self._project_or_404(owner_id, project_id)
        assets = self.store.list_assets(project_id, owner_id)
        remove_ids: set[str] = set()

        for asset in assets:
            if asset.kind not in {"presenter_video", "video"}:
                continue
            meta = asset.metadata or {}
            provider = meta.get("provider_result") or {}
            presenter_mode = str(meta.get("presenter_mode") or "").strip().lower()
            quality_state = str(meta.get("quality_state") or "").strip().upper()
            duration = provider.get("duration_seconds")
            try:
                duration_seconds = float(duration) if duration is not None else None
            except (TypeError, ValueError):
                duration_seconds = None

            is_old_headshot = asset.kind == "presenter_video" and presenter_mode in {"", "head", "headshot"}
            is_preview_only = quality_state in {"PREVIEW_ONLY", "DEMO_READY_WITH_PROVIDER_WATERMARK"}
            is_short_generated_clip = duration_seconds is not None and duration_seconds <= 8.5
            is_failed_or_processing = str(asset.status or "").upper() in {"ERROR", "FAILED", "PROCESSING"}

            if is_old_headshot or is_preview_only or is_short_generated_clip or is_failed_or_processing:
                remove_ids.add(asset.id)

        rows = self.store.delete_assets_by_ids(project_id, owner_id, remove_ids)
        removed_files = 0
        for asset in rows:
            if not asset.url:
                continue
            path = _resolve_creative_media_url(asset.url)
            if path is None or not path.is_file():
                continue
            try:
                path.unlink()
                removed_files += 1
            except OSError:
                pass

        return {
            "project_id": project_id,
            "status": "LEGACY_PREVIEWS_CLEANED",
            "deleted_asset_records": len(rows),
            "deleted_media_files": removed_files,
        }

    @serialized_media
    def request_video_generation(self, owner_id: str, project_id: str, *, job: GenerationJob | None = None) -> dict[str, Any]:
        background = job is not None
        project = self._project_or_404(owner_id, project_id)
        self.store.delete_failed_video_assets(project_id, owner_id)
        job = job or self._start_job(owner_id, project_id, "video")
        brief = self._brief_for(owner_id, project)
        scenes = self.store.list_scenes(project_id, owner_id)

        if not scenes:
            raise CreativeStudioError(
                "STORYBOARD_REQUIRED",
                "Generate the storyboard before generating scene videos.",
                http_status=422,
            )

        provider_state = video_provider().status()
        provider_unavailable = provider_state.status != "AVAILABLE"

        # Resume an unfinished provider task before advancing to the next scene.
        resume_task_id = None
        resume_asset = None
        scene_index = None
        for candidate in reversed(self.store.list_assets(project_id, owner_id)):
            if candidate.kind != "video":
                continue
            provider_result = (candidate.metadata or {}).get("provider_result") or {}
            if (
                str(provider_result.get("status") or "").upper() == "PROCESSING"
                and provider_result.get("task_id")
            ):
                pending_provider = provider_result.get("provider")
                active_provider = video_provider().provider_id
                legacy_foreign = not pending_provider and active_provider == "fal_kling_video" and not str(provider_result["task_id"]).startswith("fal-kling25:")
                if legacy_foreign or (pending_provider and pending_provider != active_provider):
                    message = "An unfinished motion job belongs to another provider. Restore that provider to finish it before switching."
                    self._finish_job(job, status="ERROR", message=message, asset_ids=[candidate.id])
                    return {"job": job.as_dict(), "asset": candidate.as_dict(), "provider": {"status": "ERROR", "message": message}, "url": None}
                resume_task_id = str(provider_result["task_id"])
                resume_asset = candidate
                brief_meta = provider_result.get("brief") or {}
                try:
                    scene_index = int(brief_meta.get("scene_index"))
                except (TypeError, ValueError):
                    scene_index = None
                break

        completed_scene_indexes: set[int] = set()
        for candidate in self.store.list_assets(project_id, owner_id):
            if candidate.kind != "video" or str(candidate.status or "").upper() != "GENERATED":
                continue
            if not candidate.url:
                continue
            candidate_path = _resolve_creative_media_url(candidate.url)
            if candidate_path is not None and not candidate_path.is_file():
                continue
            provider_result = (candidate.metadata or {}).get("provider_result") or {}
            brief_meta = provider_result.get("brief") or {}
            try:
                completed_scene_indexes.add(int(brief_meta.get("scene_index")))
            except (TypeError, ValueError):
                continue

        if scene_index is None:
            remaining = [scene.index for scene in scenes if int(scene.index) not in completed_scene_indexes]
            if not remaining:
                self._finish_job(
                    job,
                    status="GENERATED",
                    message="All storyboard scenes already have AI motion clips.",
                    asset_ids=[],
                    provider=video_provider().provider_id,
                )
                return {
                    "job": job.as_dict(),
                    "provider": {
                        "status": "GENERATED",
                        "message": "All storyboard scenes already have AI motion clips.",
                        "all_scenes_generated": True,
                        "completed_scene_indexes": sorted(completed_scene_indexes),
                    },
                    "asset": None,
                    "url": None,
                }
            scene_index = int(remaining[0])

        scene = next((row for row in scenes if int(row.index) == int(scene_index)), scenes[0])
        prompt_text = str(scene.visual_prompt or scene.description or "").strip()
        if not prompt_text:
            prompt_text = " ".join(
                part for part in [
                    project.title,
                    project.objective,
                    (brief.topic if brief else ""),
                    (brief.style if brief else ""),
                    project.tone,
                ] if part
            )

        source_image_url = None
        if not resume_task_id:
            aspect_ratio = "9:16" if str(project.platform or "").strip().lower() in {
                "tiktok", "instagram", "youtube shorts"
            } else "16:9"
            # Reuse valid source artwork on retries; don't pay for the same image
            # again after a downstream timeout or provider failure.
            reusable = next((asset for asset in reversed(self.store.list_assets(project_id, owner_id))
                if asset.kind == "image" and asset.status == "GENERATED"
                and asset.content == prompt_text and asset.url
                and (_resolve_creative_media_url(asset.url) is not None
                     and _resolve_creative_media_url(asset.url).is_file())), None)
            if reusable is None:
                # Prefer any scene-matched generated artwork before paying again.
                reusable = next((asset for asset in reversed(self.store.list_assets(project_id, owner_id))
                    if asset.kind == "image" and asset.status == "GENERATED" and asset.url
                    and (_resolve_creative_media_url(asset.url) is not None
                         and _resolve_creative_media_url(asset.url).is_file())
                    and int((asset.metadata or {}).get("scene_index") or -1) == int(scene_index)), None)
            if reusable is not None:
                image_result = {"url": reusable.url}
            elif provider_unavailable:
                image_result = {
                    "url": None,
                    "provider": {
                        "status": provider_state.status,
                        "message": (
                            provider_state.message
                            + " Generate scene artwork first, or enable a funded provider after owner budget confirmation."
                        ),
                    },
                }
            else:
                image_result = self.request_image_generation(
                    owner_id, project_id, aspect_ratio=aspect_ratio, prompt=prompt_text,
                )
            source_image_url = str(image_result.get("url") or "").strip() or None
            if not source_image_url:
                message = str(
                    (image_result.get("provider") or {}).get("message")
                    or f"Nova could not create source art for scene {scene_index}."
                )
                # Missing credentials are CONFIG_REQUIRED, not a failed render.
                # ERROR is reserved for a live provider that actually attempted work.
                if provider_unavailable:
                    blocked_status = provider_state.status or CONFIG_REQUIRED
                    result = {
                        "status": blocked_status,
                        "message": message,
                        "url": None,
                        "asset_generated": False,
                        "provider": video_provider().provider_id,
                    }
                    asset = self._save_text_asset(
                        owner_id=owner_id,
                        project_id=project_id,
                        kind="video",
                        title="Scene video provider unavailable",
                        content=prompt_text,
                        status="PROVIDER_CONFIG_REQUIRED" if blocked_status == CONFIG_REQUIRED else blocked_status,
                        metadata={"provider_result": result, "brief": {"scene_index": scene_index}},
                        url=None,
                    )
                    self._finish_job(
                        job,
                        status=blocked_status,
                        message=message,
                        asset_ids=[asset.id],
                        provider=video_provider().provider_id,
                    )
                    return {"job": job.as_dict(), "asset": asset.as_dict(), "provider": result, "url": None}
                asset = self._save_text_asset(
                    owner_id=owner_id,
                    project_id=project_id,
                    kind="video",
                    title=f"Scene {scene_index} AI motion result",
                    content=prompt_text,
                    status="ERROR",
                    metadata={"provider_result": {"status": "ERROR", "message": message, "brief": {"scene_index": scene_index}, "asset_generated": False}},
                    url=None,
                )
                self._finish_job(job, status="ERROR", message=message, asset_ids=[asset.id], provider=video_provider().provider_id)
                return {
                    "job": job.as_dict(),
                    "asset": asset.as_dict(),
                    "provider": {"status": "ERROR", "message": message, "asset_generated": False},
                    "url": None,
                }

        # When live video providers are gated/unfunded, create deliberate local
        # motion instead of leaving the project stuck or falling back to a still slideshow.
        if provider_unavailable and source_image_url and not resume_task_id and project.project_type != "short_drama":
            try:
                fallback = self._build_local_scene_motion(
                    source_image_url=source_image_url,
                    platform=project.platform,
                    duration_seconds=max(3, min(int(getattr(scene, "duration_seconds", 5) or 5), 8)),
                )
            except Exception as exc:
                fallback = {
                    "status": "ERROR",
                    "message": f"Nova local motion fallback failed safely: {type(exc).__name__}: {exc}",
                    "url": None,
                    "asset_generated": False,
                    "provider": "nova_ffmpeg_fallback",
                }
            fallback["brief"] = {
                "scene_index": scene_index,
                "scene_heading": scene.heading,
                "prompt_text": prompt_text,
                "prompt_image_url": source_image_url,
                "local_motion_reason": provider_state.status,
            }
            fallback["provider_gate"] = provider_state.message
            result = fallback
            generated_url = str(result.get("url") or "").strip() or None if result.get("asset_generated") else None
            status = result.get("status") or CONFIG_REQUIRED
            metadata = {
                "provider_result": {k: v for k, v in result.items() if k != "url"},
                "scene_index": scene_index,
                "generation_mode": "local_image_motion_fallback",
                "generation_class": "static_still_hold_preview",
                "true_ai_motion_synthesis": False,
                "lip_sync": False,
                "preview_only": True,
                "background_stable": True,
                "full_body_walking": False,
                "commercial_slideshow": False,
            }
            asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="video",
                title=f"Scene {scene_index} local motion",
                content=prompt_text,
                status="GENERATED" if generated_url else status,
                metadata=metadata,
                url=generated_url,
            )
            self._finish_job(
                job,
                status="GENERATED" if generated_url else status,
                message=str(result.get("message") or provider_state.message),
                asset_ids=[asset.id],
                provider="nova_ffmpeg_fallback",
            )
            return {"job": job.as_dict(), "asset": asset.as_dict(), "provider": result, "url": generated_url}

        if provider_unavailable:
            result = {
                "status": provider_state.status,
                "message": provider_state.message,
                "url": None,
                "asset_generated": False,
            }
            asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="video",
                title="Scene video provider unavailable",
                content=prompt_text,
                status="PROVIDER_CONFIG_REQUIRED" if provider_state.status == CONFIG_REQUIRED else provider_state.status,
                metadata={"provider_result": result, "brief": {"scene_index": scene_index}},
                url=None,
            )
            self._finish_job(job, status=provider_state.status, message=provider_state.message, asset_ids=[asset.id])
            return {"job": job.as_dict(), "asset": asset.as_dict(), "provider": result, "url": None}

        try:
            result = video_provider().generate(
                brief={
                    "project_id": project_id,
                    "title": project.title,
                    "objective": project.objective,
                    "platform": project.platform,
                    "prompt_text": prompt_text,
                    "prompt_image_url": source_image_url,
                    "resume_task_id": resume_task_id,
                    "persist_task_before_poll": background,
                    "scene_index": scene_index,
                    "scene_heading": scene.heading,
                }
            )
        except Exception as exc:
            result = {
                "status": "ERROR",
                "message": f"Video provider failed safely: {type(exc).__name__}: {exc}",
                "url": None,
                "asset_generated": False,
                "provider": video_provider().provider_id,
            }

        runway_message = str(result.get("message") or "")
        credit_exhausted = (
            str(result.get("status") or "").upper() == "ERROR"
            and (
                "not have enough credits" in runway_message.lower()
                or "insufficient credits" in runway_message.lower()
                or "credit balance" in runway_message.lower()
                or "needs credits" in runway_message.lower()
                or "fal account needs credits" in runway_message.lower()
            )
        )
        if credit_exhausted and source_image_url and not resume_task_id and project.project_type != "short_drama":
            try:
                fallback = self._build_local_scene_motion(
                    source_image_url=source_image_url,
                    platform=project.platform,
                    duration_seconds=5,
                )
            except Exception as exc:
                fallback = {
                    "status": "ERROR",
                    "message": f"Nova local motion fallback failed safely: {type(exc).__name__}: {exc}",
                    "url": None,
                    "asset_generated": False,
                    "provider": "nova_ffmpeg_fallback",
                }
            fallback["brief"] = {
                "project_id": project_id,
                "title": project.title,
                "objective": project.objective,
                "platform": project.platform,
                "prompt_text": prompt_text,
                "prompt_image_url": source_image_url,
                "resume_task_id": None,
                "scene_index": scene_index,
                "scene_heading": scene.heading,
            }
            fallback["runway_error"] = runway_message
            result = fallback

        status = result.get("status") or CONFIG_REQUIRED
        generated_url = str(result.get("url") or "").strip() or None if result.get("asset_generated") else None
        metadata = {
            "provider_result": {k: v for k, v in result.items() if k != "url"},
            "scene_index": scene_index,
            "scene_heading": scene.heading,
        }
        if resume_asset is not None:
            # Replace the pending marker so a completed task cannot be resumed
            # forever and polling doesn't create duplicate video rows.
            resume_asset.status = "PROVIDER_CONFIG_REQUIRED" if status == CONFIG_REQUIRED else status
            resume_asset.metadata = metadata
            resume_asset.url = generated_url
            asset = self.store.save_asset(resume_asset)
        else:
            asset = self._save_text_asset(
                owner_id=owner_id, project_id=project_id, kind="video",
                title=f"Scene {scene_index} AI motion result", content=prompt_text,
                status="PROVIDER_CONFIG_REQUIRED" if status == CONFIG_REQUIRED else status,
                metadata=metadata, url=generated_url,
            )
        self._finish_job(
            job,
            status="RUNNING" if background and status == "PROCESSING" else status,
            message=str(result.get("message") or status),
            asset_ids=[asset.id],
            provider=str(result.get("provider") or video_provider().provider_id),
        )
        return {
            "job": job.as_dict(),
            "asset": asset.as_dict(),
            "provider": result,
            "url": generated_url,
            "scene_index": scene_index,
            "scene_count": len(scenes),
        }

    def request_voice_generation(self, owner_id: str, project_id: str, *, script: str | None = None, voice: str | None = None, presenter: bool = False) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        if project.project_type == "short_drama":
            return self.generate_drama_voices(owner_id, project_id)
        job = self._start_job(owner_id, project_id, "voice")
        text = script or ""
        if not text:
            assets = self.store.list_assets(project_id, owner_id)
            # For short/promo video, narrate the full storyboard script first.
            for asset in reversed(assets):
                if asset.kind == "script" and asset.title == "Short video full script":
                    text = asset.content
                    break
            if not text:
                for asset in reversed(assets):
                    if asset.kind == "voiceover":
                        text = asset.content
                        break
        text = _ensure_complete_spoken_sentences(_repair_guided_demo_copy(text))
        voice_args = {"script": text or "No voiceover script available."}
        if voice:
            voice_args['voice'] = voice
        if presenter:
            voice_args['presenter'] = True
        result = voice_provider().generate(**voice_args)
        status = result.get("status") or CONFIG_REQUIRED
        generated_url = str(result.get("url") or "").strip() or None if result.get("asset_generated") else None
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="audio",
            title="Voice generation result",
            content=text or "",
            status="PROVIDER_CONFIG_REQUIRED" if status == CONFIG_REQUIRED else status,
            metadata={"provider_result": {k: v for k, v in result.items() if k != "url"}},
            url=generated_url,
        )
        self._finish_job(job, status=status, message=str(result.get("message") or status), asset_ids=[asset.id], provider=voice_provider().provider_id)
        return {"job": job.as_dict(), "asset": asset.as_dict(), "provider": result, "url": generated_url}

    @serialized_media
    def assemble_final_promo(self, owner_id: str, project_id: str) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        if project.project_type == "short_drama":
            return self.assemble_drama(owner_id, project_id)
        scenes = self.store.list_scenes(project_id, owner_id)
        if not scenes:
            raise CreativeStudioError("STORYBOARD_REQUIRED", "Generate the storyboard first.", http_status=422)

        backend_root = Path(__file__).resolve().parents[4]
        vertical = str(project.platform or "").strip().lower() in {"tiktok", "instagram", "youtube shorts"}
        width, height = (720, 1280) if vertical else (1280, 720)
        fps = 25
        scene_duration = 5

        all_assets = self.store.list_assets(project_id, owner_id)

        # A publish-ready talking presenter is already a complete narrated promo.
        # Re-encoding that MP4 on the small web service only burns memory and can
        # fail before FFmpeg starts. Promote the provider-delivered file directly
        # to the final-promo asset instead. Timed captions may travel as a sidecar
        # when burn-in was skipped for memory safety.
        def _captions_ready(metadata: dict[str, Any]) -> bool:
            return bool(
                metadata.get("captions_burned_in") is True
                or metadata.get("subtitle_url")
                or metadata.get("captions_sidecar_ready")
            )

        def _presenter_demo_eligible(item: CreativeAsset) -> bool:
            metadata = item.metadata or {}
            if presenter_publish_ready(metadata) or bool(metadata.get("demo_ready")):
                return True

            # A 30-second demo must reuse a presenter MP4 that already has
            # captions. Re-encoding that file on the 512 MiB service is what
            # runs out of memory. Preview and watermarked files stay eligible
            # for playback, but presenter_publish_ready() keeps them unpublished.
            presenter_mode = str(metadata.get("presenter_mode") or "").strip().lower()
            if presenter_mode in {"head", "half_body", "full_body"} and _captions_ready(metadata):
                return True

            # Backward compatibility for D-ID presenters created before the
            # disclosure-watermark demo policy shipped. Those rows can already
            # contain the correct head-presenter video and timed captions, but
            # their stored quality_state remains PREVIEW_ONLY. Recognize that
            # existing media in place rather than spending another provider credit.
            provider_result = metadata.get("provider_result") or {}
            provider_id = str(
                provider_result.get("provider")
                or metadata.get("provider")
                or ""
            ).strip().lower()
            return bool(
                provider_id in {"d-id", "did"}
                and presenter_mode == "head"
                and _captions_ready(metadata)
            )

        presenter = next(
            (
                item for item in reversed(all_assets)
                if item.kind == "presenter_video"
                and str(item.status or "").upper() == "GENERATED"
                and item.url
                and _presenter_demo_eligible(item)
            ),
            None,
        )
        if presenter is not None:
            presenter_path = _resolve_creative_media_url(presenter.url)
            if presenter_path is not None and presenter_path.is_file():
                presenter_meta = presenter.metadata or {}
                provider_result = presenter_meta.get("provider_result") or {}
                provider_id = str(
                    provider_result.get("provider") or presenter_meta.get("provider") or ""
                ).strip().lower()
                presenter_mode = str(presenter_meta.get("presenter_mode") or "").strip().lower()
                clean_publish = presenter_publish_ready(presenter_meta)
                legacy_demo_ready = bool(
                    not clean_publish
                    and not presenter_meta.get("demo_ready")
                    and provider_id in {"d-id", "did"}
                    and presenter_mode == "head"
                    and _captions_ready(presenter_meta)
                )
                watermarked = bool(
                    not clean_publish
                    and (
                        legacy_demo_ready
                        or presenter_meta.get("provider_watermark_preserved") is True
                        or str(presenter_meta.get("quality_state") or "").upper() == "PREVIEW_ONLY"
                        or provider_result.get("watermark_free") is False
                    )
                )
                if clean_publish:
                    render_mode = "publish_ready_presenter_passthrough"
                    promo_message = "Final AMICOR Nova promo promoted from the publish-ready Genova presenter without re-encoding."
                elif legacy_demo_ready:
                    render_mode = "legacy_did_demo_passthrough"
                    promo_message = "Final AMICOR Nova promo promoted from the existing D-ID demo presenter without re-encoding."
                else:
                    render_mode = "presenter_mp4_passthrough"
                    promo_message = "Final AMICOR Nova promo reused the existing presenter video without re-encoding."
                asset = self._save_text_asset(
                    owner_id=owner_id,
                    project_id=project_id,
                    kind="video",
                    title="Final AMICOR Nova promo",
                    content=presenter.content or "Final promo using the existing Genova presenter.",
                    status="GENERATED",
                    metadata={
                        "final_promo": True,
                        "render_mode": render_mode,
                        "presenter_asset_id": presenter.id,
                        "voice_asset_id": presenter_meta.get("voice_asset_id"),
                        "subtitle_url": presenter_meta.get("subtitle_url"),
                        "captions_burned_in": presenter_meta.get("captions_burned_in") is True,
                        "publish_ready": clean_publish,
                        "demo_ready": not clean_publish,
                        "provider_watermark_preserved": watermarked,
                        "quality_state": "PUBLISH_READY" if clean_publish else "PREVIEW_ONLY",
                        "brand_overlay": "preserved_from_presenter_asset",
                    },
                    url=presenter.url,
                )
                job = self._start_job(owner_id, project_id, "short_video_assembly")
                self._finish_job(
                    job,
                    status="GENERATED",
                    message=promo_message,
                    asset_ids=[asset.id],
                    provider="nova_presenter_passthrough",
                )
                return {"job": job.as_dict(), "asset": asset.as_dict(), "url": presenter.url}

        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as exc:
            raise CreativeStudioError(
                "FFMPEG_UNAVAILABLE",
                "Nova paused video rendering: the media engine is unavailable, and no finished presenter video could be reused. "
                + str(exc),
                http_status=422,
            ) from exc

        # Prefer the already-generated scene motion clips for final assembly.
        # Re-rendering every storyboard still is unnecessary work on the 512 MiB
        # web service and was the operation blocked by the memory guard.
        scene_clip_paths: list[Path] = []
        for scene in scenes:
            scene_clip: Path | None = None
            for candidate in reversed(all_assets):
                if candidate.kind != "video" or str(candidate.status or "").upper() != "GENERATED" or not candidate.url:
                    continue
                metadata = candidate.metadata or {}
                provider_result = metadata.get("provider_result") or {}
                brief_meta = provider_result.get("brief") or {}
                try:
                    candidate_scene_index = int(metadata.get("scene_index") or brief_meta.get("scene_index"))
                except (TypeError, ValueError):
                    continue
                if candidate_scene_index != int(scene.index):
                    continue
                candidate_path = _resolve_creative_media_url(candidate.url)
                if candidate_path is not None and candidate_path.is_file():
                    scene_clip = candidate_path
                    break
            if scene_clip is None:
                scene_clip_paths = []
                break
            scene_clip_paths.append(scene_clip)

        image_paths: list[Path] = []
        if not scene_clip_paths:
            for scene in scenes:
                prompt_text = str(scene.visual_prompt or scene.description or "").strip()
                if not prompt_text:
                    prompt_text = " ".join(
                        part for part in [project.title, project.objective, project.tone] if part
                    ).strip()
    
                image_path: Path | None = None
                for candidate in reversed(all_assets):
                    if (
                        candidate.kind == "image"
                        and str(candidate.status or "").upper() == "GENERATED"
                        and candidate.url
                        and str(candidate.content or "").strip() == prompt_text
                    ):
                        candidate_path = _resolve_creative_media_url(candidate.url)
                        if candidate_path is not None and candidate_path.is_file():
                            image_path = candidate_path
                            break
    
                if image_path is None:
                    image_result = self.request_image_generation(
                        owner_id,
                        project_id,
                        aspect_ratio="9:16" if vertical else "16:9",
                        prompt=prompt_text,
                    )
                    image_url = str(image_result.get("url") or "").strip()
                    image_path = _resolve_creative_media_url(image_url)
                    if not image_url or image_path is None or not image_path.is_file():
                        raise CreativeStudioError(
                            "SCENE_IMAGE_FAILED",
                            f"Nova could not create usable artwork for scene {scene.index}.",
                            http_status=422,
                        )
                    all_assets = self.store.list_assets(project_id, owner_id)
                image_paths.append(image_path)
    
        all_assets = self.store.list_assets(project_id, owner_id)
        audio: CreativeAsset | None = None
        for candidate in reversed(all_assets):
            if candidate.kind != "audio" or str(candidate.status or "").upper() != "GENERATED" or not candidate.url:
                continue
            candidate_path = _resolve_creative_media_url(candidate.url)
            if candidate_path is None or candidate_path.is_file():
                audio = candidate
                break
        if audio is not None and "website guided demo" in str(audio.content or "").lower():
            audio = None
        if audio is None:
            voice_result = self.request_voice_generation(owner_id, project_id)
            audio_url = str(voice_result.get("url") or "").strip()
            if not audio_url:
                raise CreativeStudioError(
                    "VOICE_GENERATION_FAILED",
                    str((voice_result.get("provider") or {}).get("message") or "Nova could not generate voice narration."),
                    http_status=422,
                )
            all_assets = self.store.list_assets(project_id, owner_id)
            audio = next(
                (
                    item for item in reversed(all_assets)
                    if item.kind == "audio"
                    and str(item.status or "").upper() == "GENERATED"
                    and item.url == audio_url
                ),
                None,
            )

        if audio is None or not audio.url:
            raise CreativeStudioError("VOICE_REQUIRED", "Nova could not locate the generated voice narration.", http_status=422)
        audio_path = _resolve_creative_media_url(audio.url)
        if audio_path is None or not audio_path.is_file():
            raise CreativeStudioError("MEDIA_MISSING", "Generated voice media is unavailable.", http_status=422)

        if scene_clip_paths and len(scene_clip_paths) == len(scenes):
            output_dir, public_prefix = _creative_media_root_and_prefix()
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"nova-final-{new_id('promo').split('_', 1)[-1]}.mp4"
            job = self._start_job(owner_id, project_id, "short_video_assembly")
            normalized_scene_clips = False
            try:
                with tempfile.TemporaryDirectory(prefix="nova-final-copy-") as temp_dir:
                    temp_root = Path(temp_dir)

                    def _write_concat_file(paths: list[Path], target: Path) -> None:
                        target.write_text(
                            "\n".join("file '" + str(path).replace("'", "'\\''") + "'" for path in paths) + "\n",
                            encoding="utf-8",
                        )

                    concat_file = temp_root / "clips.txt"
                    _write_concat_file(scene_clip_paths, concat_file)
                    joined_path = temp_root / "joined.mp4"
                    join_cmd = [
                        ffmpeg, "-y", "-f", "concat", "-safe", "0",
                        "-i", str(concat_file), "-c", "copy", str(joined_path),
                    ]
                    join_run = run_encoder(join_cmd, timeout=90, required_headroom=96 * 1024 * 1024)

                    # Provider-generated clips can differ in codec profile, dimensions,
                    # frame rate, or time base. A concat-copy failure is therefore not
                    # necessarily a memory failure. Let the failed encoder release its
                    # cgroup pages before retrying, then normalize one clip at a time
                    # using a deliberately lightweight preview profile.
                    if join_run.returncode != 0 or not joined_path.is_file() or joined_path.stat().st_size < 1024:
                        normalized_scene_clips = True
                        normalized_paths: list[Path] = []

                        recovery_deadline = time.monotonic() + 10.0
                        while time.monotonic() < recovery_deadline:
                            budget = memory_budget()
                            if budget is None or budget[1] - budget[0] >= 160 * 1024 * 1024:
                                break
                            time.sleep(0.25)

                        normalize_width, normalize_height = ((540, 960) if vertical else (960, 540))
                        normalize_fps = 20
                        vf = (
                            f"scale={normalize_width}:{normalize_height}:force_original_aspect_ratio=decrease:"
                            f"flags=fast_bilinear,"
                            f"pad={normalize_width}:{normalize_height}:(ow-iw)/2:(oh-ih)/2,"
                            f"fps={normalize_fps},format=yuv420p"
                        )
                        for offset, source_path in enumerate(scene_clip_paths):
                            normalized_path = temp_root / f"normalized-{offset + 1}.mp4"
                            normalize_cmd = [
                                ffmpeg, "-y", "-threads", "1", "-filter_threads", "1",
                                "-i", str(source_path),
                                "-vf", vf,
                                "-an",
                                "-c:v", "libx264",
                                "-threads", "1",
                                "-preset", "ultrafast",
                                "-tune", "zerolatency",
                                "-x264-params", "ref=1:bframes=0:rc-lookahead=0:sync-lookahead=0",
                                "-crf", "25",
                                "-pix_fmt", "yuv420p",
                                "-movflags", "+faststart",
                                str(normalized_path),
                            ]
                            normalize_run = run_encoder(
                                normalize_cmd,
                                timeout=120,
                                required_headroom=128 * 1024 * 1024,
                            )
                            if (
                                normalize_run.returncode != 0
                                or not normalized_path.is_file()
                                or normalized_path.stat().st_size < 1024
                            ):
                                detail = (normalize_run.stderr or normalize_run.stdout or "")[-1800:]
                                raise RuntimeError(
                                    f"scene {offset + 1} normalization failed: {detail}"
                                )
                            normalized_paths.append(normalized_path)

                        concat_file = temp_root / "normalized-clips.txt"
                        _write_concat_file(normalized_paths, concat_file)
                        joined_path = temp_root / "joined-normalized.mp4"
                        normalized_join_cmd = [
                            ffmpeg, "-y", "-f", "concat", "-safe", "0",
                            "-i", str(concat_file), "-c", "copy", str(joined_path),
                        ]
                        normalized_join_run = run_encoder(
                            normalized_join_cmd,
                            timeout=90,
                            required_headroom=96 * 1024 * 1024,
                        )
                        if (
                            normalized_join_run.returncode != 0
                            or not joined_path.is_file()
                            or joined_path.stat().st_size < 1024
                        ):
                            detail = (
                                normalized_join_run.stderr or normalized_join_run.stdout or ""
                            )[-1800:]
                            raise RuntimeError("normalized scene join failed: " + detail)

                    muxed_path = temp_root / "muxed.mp4"
                    _mux_video_with_full_narration(
                        ffmpeg=ffmpeg,
                        video_path=joined_path,
                        audio_path=audio_path,
                        muxed_path=muxed_path,
                    )

                    polished = self._polish_final_promo_mp4(
                        muxed_path,
                        output_path=output_path,
                        audio_asset=audio,
                        scenes=scenes,
                        vertical=vertical,
                        width=width,
                        height=height,
                    )
                    captions_burned = bool(polished.get("captions_burned_in"))
                    subtitle_url = polished.get("subtitle_url")
            except Exception as exc:
                self._finish_job(job, status="ERROR", message=str(exc), asset_ids=[], provider="nova_ffmpeg_copy")
                raise CreativeStudioError(
                    "FINAL_ASSEMBLY_FAILED",
                    f"Nova final promo assembly failed: {str(exc)[-1200:]}",
                    http_status=422,
                ) from exc

            public_url = public_prefix + "/" + output_path.name
            asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="video",
                title="Final AMICOR Nova promo",
                content="Final promo assembled from existing generated scene clips with Nova voice narration.",
                status="GENERATED",
                metadata={
                    "final_promo": True,
                    "render_mode": (
                        "scene_clip_normalize_then_concat"
                        if normalized_scene_clips
                        else "scene_clip_concat_copy"
                    ),
                    "scene_count": len(scenes),
                    "voice_asset_id": audio.id,
                    "brand_overlay": "preserved_from_scene_assets",
                    "captions_burned_in": captions_burned,
                    "subtitle_url": subtitle_url,
                    "cta_fade": "getamicor.com",
                    "commercial_slideshow": False,
                    "commercial_ready_candidate": False,
                    "preview_only": True,
                    "true_ai_motion_synthesis": False,
                    "genuine_motion_certified": False,
                    "lip_sync": False,
                    "publish_ready": False,
                    "owner_review_required": True,
                },
                url=public_url,
            )
            self._finish_job(
                job,
                status="GENERATED",
                message=(
                    "Final AMICOR Nova promo assembled after low-memory scene normalization."
                    if normalized_scene_clips
                    else "Final AMICOR Nova promo assembled with motion clips, English voice, captions, and CTA fade."
                ),
                asset_ids=[asset.id],
                provider="nova_ffmpeg_copy",
            )
            return {"job": job.as_dict(), "asset": asset.as_dict(), "url": public_url}

        # Convert each storyboard image into a stable still-hold MP4, then assemble.
        # This path is preview-only and is not genuine walking or lip sync.
        motion_paths: list[Path] = []
        output_dir_tmp, public_prefix_tmp = _creative_media_root_and_prefix()
        output_dir_tmp.mkdir(parents=True, exist_ok=True)
        for offset, image_path in enumerate(image_paths):
            staged = output_dir_tmp / f"nova-still-source-{new_id('scene').split('_', 1)[-1]}{image_path.suffix or '.png'}"
            staged.write_bytes(image_path.read_bytes())
            staged_url = public_prefix_tmp + "/" + staged.name
            motion = self._build_local_scene_motion(
                source_image_url=staged_url,
                platform=project.platform,
                duration_seconds=max(
                    3,
                    min(int(getattr(scenes[offset], "duration_seconds", scene_duration) or scene_duration), 8),
                ),
            )
            motion_url = str(motion.get("url") or "").strip()
            motion_path = _resolve_creative_media_url(motion_url)
            if not motion.get("asset_generated") or motion_path is None or not motion_path.is_file():
                raise CreativeStudioError(
                    "LOCAL_MOTION_REQUIRED",
                    f"Nova refused a static slideshow for scene {offset + 1}. Local motion could not be created: "
                    + str(motion.get("message") or "unknown error"),
                    http_status=422,
                )
            motion_paths.append(motion_path)

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"nova-final-{new_id('promo').split('_', 1)[-1]}.mp4"
        job = self._start_job(owner_id, project_id, "short_video_assembly")

        try:
            with tempfile.TemporaryDirectory(prefix="nova-final-") as temp_dir:
                temp_root = Path(temp_dir)
                concat_file = temp_root / "clips.txt"
                concat_file.write_text(
                    "\n".join("file '" + str(path).replace("'", "'\\''") + "'" for path in motion_paths) + "\n",
                    encoding="utf-8",
                )
                joined_path = temp_root / "joined.mp4"
                join_run = run_encoder(
                    [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(joined_path)],
                    timeout=120,
                    required_headroom=96 * 1024 * 1024,
                )
                if join_run.returncode != 0 or not joined_path.is_file():
                    detail = (join_run.stderr or join_run.stdout or "")[-1800:]
                    raise RuntimeError("local motion join failed: " + detail)

                muxed_path = temp_root / "muxed.mp4"
                try:
                    _mux_video_with_full_narration(
                        ffmpeg=ffmpeg,
                        video_path=joined_path,
                        audio_path=audio_path,
                        muxed_path=muxed_path,
                    )
                except RuntimeError as mux_exc:
                    raise RuntimeError("local motion audio mux failed: " + str(mux_exc)) from mux_exc

                polished = self._polish_final_promo_mp4(
                    muxed_path,
                    output_path=output_path,
                    audio_asset=audio,
                    scenes=scenes,
                    vertical=vertical,
                    width=width,
                    height=height,
                )
        except Exception as exc:
            self._finish_job(job, status="ERROR", message=str(exc), asset_ids=[], provider="nova_ffmpeg_local_motion")
            raise CreativeStudioError(
                "FINAL_ASSEMBLY_FAILED",
                f"Nova final promo render failed: {str(exc)[-1200:]}",
                http_status=422,
            ) from exc

        public_url = public_prefix + "/" + output_path.name
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="video",
            title="Final AMICOR Nova promo",
            content="Final promo rendered from local still-hold previews with Nova voice narration, captions, and getamicor.com CTA fade. Not genuine motion.",
            status="GENERATED",
            metadata={
                "final_promo": True,
                "render_mode": "local_motion_not_slideshow",
                "scene_count": len(scenes),
                "voice_asset_id": audio.id,
                "brand_overlay": "optional_owner_review",
                "captions_burned_in": bool(polished.get("captions_burned_in")),
                "subtitle_url": polished.get("subtitle_url"),
                "cta_fade": "getamicor.com",
                "commercial_slideshow": False,
                "commercial_ready_candidate": False,
                "publish_ready": False,
                "owner_review_required": True,
                "generation_mode": "local_image_motion_fallback",
                "generation_class": "static_still_hold_preview",
                "true_ai_motion_synthesis": False,
                "lip_sync": False,
                "preview_only": True,
                "background_stable": True,
                "full_body_walking": False,
            },
            url=public_url,
        )
        self._finish_job(
            job,
            status="GENERATED",
            message="Final AMICOR Nova promo rendered from local still-hold previews. Not genuine motion or lip sync.",
            asset_ids=[asset.id],
            provider="nova_ffmpeg_local_motion",
        )
        return {"job": job.as_dict(), "asset": asset.as_dict(), "url": public_url}


    def _polish_final_promo_mp4(
        self,
        muxed_path: Path,
        *,
        output_path: Path,
        audio_asset: CreativeAsset,
        scenes: list[CreativeScene],
        vertical: bool,
        width: int,
        height: int,
    ) -> dict[str, Any]:
        """Burn English captions + getamicor.com CTA fade onto the assembled MP4 when memory allows."""
        from app.core.nova.creative_studio.presenter_media import (
            burn_captions_and_cta_fade,
            even_spaced_cues,
        )

        provider_result = (audio_asset.metadata or {}).get("provider_result") or {}
        cues = provider_result.get("caption_cues")
        script = " ".join(
            str(scene.voiceover_text or scene.subtitle_text or "").strip()
            for scene in scenes
            if str(scene.voiceover_text or scene.subtitle_text or "").strip()
        )
        if not script:
            script = str(audio_asset.content or "").strip()
        if not cues:
            # Approximate duration from scene plan when whisper cues are unavailable.
            approx = sum(float(getattr(scene, "duration_seconds", 5) or 5) for scene in scenes) or 30.0
            cues = even_spaced_cues(script or "Visit getamicor.com", approx)

        try:
            polished, srt = burn_captions_and_cta_fade(
                muxed_path,
                cues,
                width=width if vertical else max(width, 720),
                height=height if vertical else max(height, 720),
                cta_text="getamicor.com",
                fade_seconds=2.5,
            )
            output_path.write_bytes(polished.read_bytes())
            srt_dest = output_path.with_suffix(".srt")
            srt_dest.write_text(srt.read_text(encoding="utf-8"), encoding="utf-8")
            public_prefix = _creative_media_root_and_prefix()[1]
            return {
                "captions_burned_in": True,
                "subtitle_url": public_prefix + "/" + srt_dest.name,
            }
        except Exception as exc:
            # Preserve the muxed MP4 rather than failing the whole commercial when
            # caption burn-in is blocked by memory; attach an SRT sidecar when possible.
            output_path.write_bytes(muxed_path.read_bytes())
            subtitle_url = None
            try:
                from app.core.nova.creative_studio.presenter_media import srt_text
                srt_dest = output_path.with_suffix(".srt")
                srt_dest.write_text(srt_text(cues), encoding="utf-8")
                subtitle_url = _creative_media_root_and_prefix()[1] + "/" + srt_dest.name
            except Exception:
                subtitle_url = None
            return {
                "captions_burned_in": False,
                "captions_sidecar_ready": bool(subtitle_url),
                "subtitle_url": subtitle_url,
                "caption_render_error": str(exc),
            }

    def preflight_quote(self, owner_id: str, project_id: str) -> dict[str, Any]:
        from app.core.nova.creative_studio.preflight import quote_project_render

        project = self._project_or_404(owner_id, project_id)
        scenes = self.store.list_scenes(project_id, owner_id)
        scene_count = len(scenes) or (6 if int(project.duration_target or 30) == 30 else 4)
        quote = quote_project_render(
            scene_count=scene_count,
            include_voice=True,
            include_images=True,
            include_presenter_lipsync=True,
            include_cloud_captions=True,
            duration_target=int(project.duration_target or 30),
        )
        meta = dict(project.metadata or {})
        confirmation = meta.get("budget_confirmation") or {}
        quote["project_id"] = project_id
        quote["owner_budget_confirmed"] = bool(confirmation.get("confirmed"))
        quote["confirmation"] = confirmation or None
        return quote

    def confirm_render_budget(
        self,
        owner_id: str,
        project_id: str,
        *,
        confirmed: bool,
        acknowledged_estimate_usd: float | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        project = self._project_or_404(owner_id, project_id)
        quote = self.preflight_quote(owner_id, project_id)
        if confirmed and quote.get("paid_render_allowed") is False:
            raise CreativeStudioError(
                "PAID_RENDER_BLOCKED",
                "Paid provider renders are blocked until fal balance is funded and owner-approved. "
                "Local motion / offline assembly may still run without provider charges.",
                http_status=422,
            )
        meta = dict(project.metadata or {})
        meta["budget_confirmation"] = {
            "confirmed": bool(confirmed),
            "acknowledged_estimate_usd": acknowledged_estimate_usd,
            "quote_estimated_total_usd": quote.get("estimated_total_usd"),
            "note": str(note or "")[:500],
            "confirmed_at": _now() if confirmed else None,
        }
        project.metadata = meta
        project.updated_at = _now()
        self.store.save_project(project)
        return {"project_id": project_id, "budget_confirmation": meta["budget_confirmation"], "quote": quote}

    def require_budget_confirmation_for_paid(self, owner_id: str, project_id: str) -> None:
        from app.core.nova.creative_studio.flags import (
            image_provider_live_enabled,
            talking_presenter_provider_live_enabled,
            video_provider_live_enabled,
            voice_provider_live_enabled,
        )

        if not any(
            [
                image_provider_live_enabled(),
                voice_provider_live_enabled(),
                video_provider_live_enabled(),
                talking_presenter_provider_live_enabled(),
            ]
        ):
            return
        project = self._project_or_404(owner_id, project_id)
        confirmation = (project.metadata or {}).get("budget_confirmation") or {}
        if confirmation.get("confirmed") is True:
            return
        raise CreativeStudioError(
            "BUDGET_CONFIRMATION_REQUIRED",
            "Owner budget confirmation is required before paid Creative Studio provider renders. "
            "Run preflight, review the estimate, then confirm. No automatic purchases.",
            http_status=422,
        )

    def persist_browser_final_promo(
        self,
        owner_id: str,
        project_id: str,
        *,
        data: bytes,
        filename: str = "amicor-nova-final-promo.webm",
        content_type: str = "video/webm",
        source: str = "browser_assembly",
    ) -> dict[str, Any]:
        self._project_or_404(owner_id, project_id)
        if not data:
            raise CreativeStudioError("EMPTY_UPLOAD", "The browser final promo file was empty.", http_status=422)
        if len(data) > 150 * 1024 * 1024:
            raise CreativeStudioError("UPLOAD_TOO_LARGE", "The browser final promo is larger than 150 MB.", http_status=422)

        if source not in {"browser_assembly", "owner_import"}:
            raise CreativeStudioError("INVALID_UPLOAD_SOURCE", "Unsupported media upload source.", http_status=422)
        imported = source == "owner_import"
        if imported and (
            Path(filename or "").suffix.lower() != ".mp4"
            or content_type not in {"video/mp4", "application/octet-stream"}
            or len(data) < 12 or data[4:8] != b"ftyp"
        ):
            raise CreativeStudioError("INVALID_MP4", "Choose a valid MP4 video file.", http_status=422)

        suffix = Path(filename or "").suffix.lower()
        if suffix not in {".webm", ".mp4"}:
            suffix = ".mp4" if str(content_type or "").lower() == "video/mp4" else ".webm"

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"nova-browser-final-{new_id('promo').split('_', 1)[-1]}{suffix}"
        output_path.write_bytes(data)

        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="video",
            title=("Imported commercial: " + Path(filename).name[:180]) if imported else "Final AMICOR Nova promo",
            content=("Owner-imported finished MP4. Original bytes preserved; playback and commercial approval remain separate.") if imported else "Final promo assembled safely in the owner's browser from generated Creative Studio assets.",
            status="GENERATED",
            metadata={
                "final_promo": True,
                "render_mode": "owner_import" if imported else "browser_safe_upload",
                "source": source,
                "original_filename": Path(filename).name[:255],
                "sha256": hashlib.sha256(data).hexdigest(),
                "publish_ready": False,
                "owner_review_required": True,
                "commercial_ready_candidate": suffix == ".mp4",
                "commercial_slideshow": "slideshow" in str(filename or "").lower(),
                "content_type": content_type,
                "file_size_bytes": len(data),
                "acceptance_note": (
                    "Browser WebM uploads are review helpers only. Commercial acceptance requires a motion MP4 "
                    "with English voice continuity, captions, and getamicor.com CTA — not a still slideshow."
                ),
            },
            url=public_prefix + "/" + output_path.name,
        )
        job = self._start_job(owner_id, project_id, "short_video_assembly")
        self._finish_job(
            job,
            status="GENERATED",
            message="Finished MP4 imported successfully." if imported else "Browser-safe final AMICOR Nova promo saved successfully.",
            asset_ids=[asset.id],
            provider="nova_owner_media_import" if imported else "nova_browser_mediarecorder",
        )
        return {"asset": asset.as_dict(), "url": asset.url, "status": "GENERATED"}


    def click_destinations(self, platform: str, *, verify: bool = False) -> dict[str, Any]:
        from app.core.nova.creative_studio.click_destinations import replacement_pack, verify_click_destination

        pack = replacement_pack(platform)
        if verify:
            probed = verify_click_destination(pack["website_field_url"])
            pack.update(
                {
                    "http_status": probed["http_status"],
                    "final_url": probed["final_url"],
                    "redirect_chain": probed["chain"],
                    "classification": probed["classification"],
                    "verified": probed["verified"],
                }
            )
        pack["publish"] = False
        return pack

    def record_click_destination(
        self,
        owner_id: str,
        project_id: str,
        platform: str,
        *,
        fetch=None,
    ) -> dict[str, Any]:
        """Verify the first-party profile URL and store that result. Clients cannot set verified."""
        from app.core.nova.creative_studio.click_destinations import replacement_pack, verify_click_destination

        project = self._project_or_404(owner_id, project_id)
        pack = replacement_pack(platform or project.platform)
        pack["verified"] = False
        pack["http_status"] = None
        probed = verify_click_destination(pack["website_field_url"], fetch=fetch)
        pack.update(
            {
                "http_status": probed["http_status"],
                "final_url": probed["final_url"],
                "redirect_chain": probed["chain"],
                "classification": probed["classification"],
                "verified": bool(
                    probed.get("verified") is True
                    and probed.get("classification") == "first_party_nova"
                ),
            }
        )
        pack["publish"] = False
        pack["commercial_complete"] = False
        stored = {key: value for key, value in pack.items() if key != "redirect_chain"}
        metadata = dict(project.metadata or {})
        metadata["click_destination"] = stored
        project.metadata = metadata
        project.updated_at = _now()
        self.store.save_project(project)
        for asset in reversed(self.store.list_assets(project_id, owner_id)):
            asset_meta = dict(asset.metadata or {})
            if asset.kind != "video" or not asset_meta.get("final_promo"):
                continue
            asset_meta["click_destination"] = stored
            asset.metadata = asset_meta
            self.store.save_asset(asset)
            break
        detail = self.get_project(owner_id, project_id)
        return {
            **stored,
            "redirect_chain": pack.get("redirect_chain") or [],
            "brand_saved": bool(detail.get("brand")),
            "commercial_complete": False,
        }

    def persist_click_destination(
        self,
        owner_id: str,
        project_id: str,
        *,
        platform: str = "TikTok",
        destinations: dict[str, Any] | None = None,
        verify: bool = True,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist verified interactive commercial pack on project metadata."""
        from app.core.nova.creative_studio.interactive_commercial import (
            interactive_commercial_pack,
            merge_destination_overrides,
        )

        project = self._project_or_404(owner_id, project_id)
        metadata = dict(project.metadata or {})
        prior = metadata.get("interactive_commercial") if isinstance(metadata.get("interactive_commercial"), dict) else {}
        merged = merge_destination_overrides(prior, destinations)
        pack = interactive_commercial_pack(platform, destinations=merged, verify=verify)
        pack["destinations"] = {
            overlay["intent"]: overlay["destination"] for overlay in pack.get("overlays") or []
        }
        metadata["interactive_commercial"] = pack
        metadata["click_destination"] = {
            "website_field_url": pack.get("website_field_url"),
            "classification": pack.get("classification"),
            "verified": pack.get("verified"),
            "publish": False,
            "burned_mp4_text_clickable": False,
        }
        project.metadata = metadata
        self.store.save_project(project)
        pack["project_id"] = project_id
        pack["organization_id"] = organization_id
        return pack

    def interactive_player_config(
        self,
        owner_id: str,
        project_id: str,
        *,
        asset_id: str | None = None,
    ) -> dict[str, Any]:
        """Authenticated first-party player config with overlays (not public publish)."""
        from app.core.nova.creative_studio.interactive_commercial import interactive_commercial_pack

        project = self._project_or_404(owner_id, project_id)
        assets = self.store.list_assets(project_id, owner_id)
        videos = [
            asset
            for asset in assets
            if asset.kind in {"video", "presenter_video"}
            and str(asset.status or "").upper() == "GENERATED"
            and (asset.url or asset.id)
        ]
        selected = None
        if asset_id:
            selected = next((asset for asset in videos if asset.id == asset_id), None)
            if selected is None:
                raise CreativeStudioError("ASSET_NOT_FOUND", "Video asset not found.", http_status=404)
        elif videos:
            commercial = [
                asset
                for asset in videos
                if (asset.metadata or {}).get("render_mode") == "existing_asset_commercial_30s"
            ]
            preferred = str((project.metadata or {}).get("commercial_asset_id") or "").strip()
            selected = next((asset for asset in commercial if asset.id == preferred), None)
            if selected is None and commercial:
                selected = commercial[-1]
            if selected is None:
                # Newest GENERATED video for playback/CTA verification.
                selected = videos[-1]
        meta = dict(project.metadata or {})
        pack = meta.get("interactive_commercial")
        if not isinstance(pack, dict) or not pack.get("overlays"):
            pack = interactive_commercial_pack(str(project.platform or "website"))
        video_url = None
        download_url = None
        selected_id = None
        if selected is not None:
            selected_id = selected.id
            download_url = f"/api/nova/creative/projects/{project_id}/assets/{selected.id}/file"
            video_url = download_url
        return {
            "project_id": project_id,
            "asset_id": selected_id,
            "video_url": video_url,
            "download_url": download_url,
            "interactive_commercial": pack,
            "overlays": pack.get("overlays") or [],
            "qr": pack.get("qr"),
            "burned_mp4_text_clickable": False,
            "publish": False,
            "external_publishing": False,
        }

    def record_project_conversion(
        self,
        owner_id: str,
        project_id: str,
        *,
        cta_intent: str,
        destination: str,
        consent_granted: bool,
        asset_id: str | None = None,
        platform: str | None = None,
        organization_id: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.conversion_tracking import record_conversion_event
        from app.core.nova.creative_studio.creative_ops_report import (
            build_creative_status_strip,
            store_creative_ops_report,
        )

        self._project_or_404(owner_id, project_id)
        result = record_conversion_event(
            organization_id=organization_id,
            project_id=project_id,
            asset_id=asset_id,
            cta_intent=cta_intent,
            destination=destination,
            consent_granted=consent_granted,
            platform=platform,
            user_agent=user_agent,
        )
        if result.get("recorded"):
            try:
                store_creative_ops_report(
                    organization_id,
                    {
                        **build_creative_status_strip(),
                        "last_conversion": result.get("event"),
                    },
                )
            except Exception:
                pass
        return result

    def project_conversion_summary(
        self,
        owner_id: str,
        project_id: str,
        *,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.conversion_tracking import conversion_summary

        self._project_or_404(owner_id, project_id)
        return conversion_summary(organization_id=organization_id, project_id=project_id)

    def _project_voice_license(self, owner_id: str, project_id: str) -> str | None:
        project = self._project_or_404(owner_id, project_id)
        acceptance = (project.metadata or {}).get("voice_license_acceptance") or {}
        if acceptance.get("accepted") is True:
            return "GREEN"
        return None

    def accept_voice_license(
        self,
        owner_id: str,
        project_id: str,
        *,
        accepted: bool = True,
        note: str = "",
    ) -> dict[str, Any]:
        """Owner accepts the Studio neural voice source for this commercial (AMBER → GREEN)."""
        project = self._project_or_404(owner_id, project_id)
        meta = dict(project.metadata or {})
        meta["voice_license_acceptance"] = {
            "accepted": bool(accepted),
            "note": str(note or "")[:500],
            "accepted_at": _now() if accepted else None,
            "engine": "edge-tts",
            "statement": (
                "Owner accepts the free Microsoft Edge neural TTS voice used by AMICOR Studio "
                "for this project's commercial narration. No paid provider credits were purchased."
            ),
        }
        project.metadata = meta
        project.updated_at = _now()
        self.store.save_project(project)
        return {
            "project_id": project_id,
            "license_status": "GREEN" if accepted else "AMBER",
            "voice_license_acceptance": meta["voice_license_acceptance"],
        }

    def _resolve_genova_presenter_image(self, owner_id: str, project_id: str) -> Path | None:
        """Prefer project Genova full-body stills; fall back to known media-root plates."""
        preferred_names = (
            "nova-c4edd02f88a04f7081a79a18fd98a935.png",
            "nova-18f6ccddce0249f7a77e696c808fdf89.png",
        )
        assets = [
            asset
            for asset in self.store.list_assets(project_id, owner_id)
            if asset.kind == "image"
            and asset.url
            and str(asset.status or "").upper() == "GENERATED"
        ]

        def _is_genova(asset: CreativeAsset) -> bool:
            content = str(asset.content or "").lower()
            return (
                "genova presenter v2" in content
                or (
                    ("black woman" in content or "african american woman" in content)
                    and "presenter" in content
                )
            )

        scored: list[tuple[int, Path]] = []
        for asset in assets:
            path = _resolve_creative_media_url(asset.url)
            if path is None or not path.is_file():
                continue
            name = path.name.lower()
            score = 0
            if name in preferred_names:
                score += 100
            if _is_genova(asset):
                score += 50
            if name.startswith("nova-") and name.endswith(".png"):
                score += 5
            if score:
                scored.append((score, path))
        if scored:
            scored.sort(key=lambda item: item[0], reverse=True)
            return scored[0][1]

        root, _prefix = _creative_media_root_and_prefix()
        for name in preferred_names:
            candidate = root / name
            if candidate.is_file():
                return candidate
        return None

    def genuine_motion_status(self) -> dict[str, Any]:
        from app.core.nova.creative_studio.genuine_motion import genuine_motion_readiness

        return genuine_motion_readiness()


    def genuine_motion_estimate(
        self,
        owner_id: str,
        project_id: str,
        *,
        include_30s: bool = True,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.genuine_motion import estimate_genuine_commercial_usd

        self._project_or_404(owner_id, project_id)
        estimate = estimate_genuine_commercial_usd(
            proof_seconds=5,
            commercial_seconds=30 if include_30s else 5,
        )
        if not include_30s:
            # Proof-only estimate: first two line items.
            items = [row for row in estimate["line_items"] if str(row.get("id") or "").startswith("proof_")]
            total = round(sum(float(row["estimated_usd"]) for row in items), 4)
            estimate = {**estimate, "line_items": items, "estimated_total_usd": total}
        return {
            "project_id": project_id,
            "readiness": self.genuine_motion_status(),
            "estimate": estimate,
            "purchases_credits": False,
            "publish": False,
            "sales_enabled": False,
        }


    @serialized_media
    def assemble_genuine_walking_proof(
        self,
        owner_id: str,
        project_id: str,
        *,
        budget_ceiling_usd: float | None = None,
        script: str | None = None,
        resume_i2v_task_id: str | None = None,
        resume_lipsync_task_id: str | None = None,
        dry_run: bool = False,
        allow_existing_credits: bool = False,
        presenter_image_path: str | None = None,
        poll_seconds: int = 300,
    ) -> dict[str, Any]:
        """5s genuine Kling v3 walk + lipsync. Hard budget gate; no credit purchase."""
        from pathlib import Path as _Path

        from app.core.nova.creative_studio.genuine_motion import (
            GenuineMotionBudgetError,
            WALK_PROMPT_5S,
            NEGATIVE_PROMPT,
            assert_budget_allows,
            estimate_kling_v3_i2v_usd,
            estimate_lipsync_usd,
            genuine_motion_readiness,
        )
        from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider, FalKlingV3VideoProvider
        from app.core.nova.creative_studio.walking_presenter import (
            DEFAULT_SCRIPT,
            synthesize_female_narration,
            validate_presenter_mp4,
        )

        project = self._project_or_404(owner_id, project_id)
        readiness = genuine_motion_readiness()
        est_i2v = estimate_kling_v3_i2v_usd(duration_seconds=5, generate_audio=False)
        est_lip = estimate_lipsync_usd(clip_count=1)
        estimated = round(est_i2v + est_lip, 4)
        try:
            budget = assert_budget_allows(estimated, ceiling_usd=budget_ceiling_usd)
        except GenuineMotionBudgetError as exc:
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc

        # Owner may authorize using existing fal credits without flipping permanent Render flags:
        # allow_existing_credits requires FAL_KEY + explicit ceiling and still never tops up.
        live_ok = bool(readiness.get("live_ready")) or (
            bool(allow_existing_credits)
            and bool(readiness.get("fal_key_present"))
            and budget.get("allowed") is True
        )
        if dry_run or not live_ok:
            return {
                "status": "BLOCKED" if not live_ok else "DRY_RUN",
                "dry_run": True,
                "estimated_usd": estimated,
                "budget": budget,
                "readiness": readiness,
                "true_ai_motion_synthesis": False,
                "message": (
                    readiness.get("blocker")
                    or "Dry run only — set live Kling flags and a dollar ceiling, then retry without dry_run."
                ),
                "purchases_credits": False,
                "publish": False,
                "minimum_additional_credit_usd_if_unfunded": estimated,
            }

        from app.core.nova.creative_studio.genuine_motion import (
            activate_genuine_motion_session_live,
            restore_genuine_motion_session_live,
        )

        session_env = activate_genuine_motion_session_live() if allow_existing_credits else {}
        try:
            return self._assemble_genuine_walking_proof_live(
                owner_id=owner_id,
                project_id=project_id,
                project=project,
                budget=budget,
                estimated=estimated,
                script=script,
                resume_i2v_task_id=resume_i2v_task_id,
                resume_lipsync_task_id=resume_lipsync_task_id,
                presenter_image_path=presenter_image_path,
                poll_seconds=poll_seconds,
            )
        finally:
            if session_env:
                restore_genuine_motion_session_live(session_env)


    def _assemble_genuine_walking_proof_live(
        self,
        *,
        owner_id: str,
        project_id: str,
        project: Any,
        budget: dict[str, Any],
        estimated: float,
        script: str | None,
        resume_i2v_task_id: str | None,
        resume_lipsync_task_id: str | None,
        presenter_image_path: str | None,
        poll_seconds: int,
    ) -> dict[str, Any]:
        from pathlib import Path as _Path

        from app.core.nova.creative_studio.genuine_motion import (
            NEGATIVE_PROMPT,
            WALK_PROMPT_5S,
            estimate_lipsync_usd,
        )
        from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider, FalKlingV3VideoProvider
        from app.core.nova.creative_studio.walking_presenter import (
            DEFAULT_SCRIPT,
            synthesize_female_narration,
            validate_presenter_mp4,
        )

        presenter_image = None
        if presenter_image_path:
            candidate = _Path(str(presenter_image_path))
            if candidate.is_file():
                presenter_image = candidate
        if presenter_image is None:
            presenter_image = self._resolve_genova_presenter_image(owner_id, project_id)
        if presenter_image is None:
            raise CreativeStudioError(
                "PRESENTER_IMAGE_REQUIRED",
                "Genuine walking needs a Genova/full-body presenter still on the project media store.",
                http_status=422,
            )

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = new_id("gwalk").split("_", 1)[-1]
        job = self._start_job(owner_id, project_id, "genuine_walking_proof_5s")
        narration_script = " ".join(str(script or DEFAULT_SCRIPT).split())
        audio_mp3 = output_dir / f"nova-genuine-narration-{token}.mp3"
        try:
            narration = synthesize_female_narration(
                narration_script,
                audio_mp3,
                voice="en-US-JennyNeural",
                rate="+0%",
            )
        except Exception as exc:
            self._finish_job(job, status="ERROR", message=str(exc)[:400], asset_ids=[], provider="fal_kling_v3")
            raise CreativeStudioError("NARRATION_FAILED", str(exc)[:400], http_status=422) from exc

        self._progress_job(job, progress=0.15, message="Submitting Kling v3 image-to-video…")
        i2v = FalKlingV3VideoProvider().generate(
            brief={
                "prompt_image_url": str(presenter_image),
                "prompt_text": WALK_PROMPT_5S,
                "negative_prompt": NEGATIVE_PROMPT,
                "duration_seconds": 5,
                "generate_audio": False,
                "resume_task_id": resume_i2v_task_id,
                "persist_task_before_poll": False,
                "poll_seconds": max(60, int(poll_seconds or 300)),
            }
        )
        if i2v.get("status") == "PROCESSING":
            self._finish_job(
                job,
                status="PROCESSING",
                message=str(i2v.get("message") or "Kling v3 still processing"),
                asset_ids=[],
                provider="fal_kling_v3",
            )
            return {
                "status": "PROCESSING",
                "stage": "image_to_video",
                "task_id": i2v.get("task_id"),
                "job": job.as_dict(),
                "estimated_usd": estimated,
                "budget": budget,
                "true_ai_motion_synthesis": False,
                "message": i2v.get("message"),
                "resume": {"resume_i2v_task_id": i2v.get("task_id")},
            }
        if i2v.get("status") != "GENERATED" or not i2v.get("url"):
            message = str(i2v.get("message") or "Kling v3 failed")
            self._finish_job(job, status="ERROR", message=message, asset_ids=[], provider="fal_kling_v3")
            needs_credits = "needs credits" in message.lower() or "402" in message
            raise CreativeStudioError(
                "GENUINE_I2V_NEEDS_CREDITS" if needs_credits else "GENUINE_I2V_FAILED",
                (
                    f"{message} Exact minimum additional credit to retry 5s proof: "
                    f"${estimated:.2f} USD (planning). No top-up performed."
                    if needs_credits
                    else message
                ),
                http_status=402 if needs_credits else 422,
            )

        self._progress_job(job, progress=0.55, message="Applying Kling lipsync to walking clip…")
        lipsync_video = str(i2v.get("provider_video_url") or i2v.get("url"))
        lipsync = FalKlingLipSyncProvider().generate_lipsync(
            video_url=lipsync_video,
            audio_url=str(audio_mp3),
            resume_task_id=resume_lipsync_task_id,
            poll_seconds=max(90, int(poll_seconds or 300)),
        )
        if lipsync.get("status") == "PROCESSING":
            self._finish_job(
                job,
                status="PROCESSING",
                message=str(lipsync.get("message") or "Kling lipsync still processing"),
                asset_ids=[],
                provider="fal_kling_lipsync",
            )
            return {
                "status": "PROCESSING",
                "stage": "lipsync",
                "task_id": lipsync.get("task_id"),
                "i2v_url": i2v.get("url"),
                "job": job.as_dict(),
                "estimated_usd": estimated,
                "budget": budget,
                "true_ai_motion_synthesis": False,
                "resume": {
                    "resume_i2v_task_id": i2v.get("task_id"),
                    "resume_lipsync_task_id": lipsync.get("task_id"),
                },
            }
        if lipsync.get("status") != "GENERATED" or not lipsync.get("url"):
            message = str(lipsync.get("message") or "Kling lipsync failed")
            self._finish_job(
                job,
                status="ERROR",
                message=message,
                asset_ids=[],
                provider="fal_kling_lipsync",
            )
            needs_credits = "needs credits" in message.lower() or "402" in message
            raise CreativeStudioError(
                "GENUINE_LIPSYNC_NEEDS_CREDITS" if needs_credits else "GENUINE_LIPSYNC_FAILED",
                (
                    f"{message} Exact minimum additional credit to retry lipsync: "
                    f"${estimate_lipsync_usd(clip_count=1):.2f} USD (planning). No top-up performed."
                    if needs_credits
                    else message
                ),
                http_status=402 if needs_credits else 422,
            )

        final_url = str(lipsync.get("url"))
        local = _resolve_creative_media_url(final_url)
        if local is None or not local.is_file():
            self._finish_job(job, status="ERROR", message="Saved Kling video missing on disk", asset_ids=[], provider="fal_kling_lipsync")
            raise CreativeStudioError("GENUINE_MEDIA_MISSING", "Kling output was not saved locally.", http_status=422)
        try:
            validation = validate_presenter_mp4(local, min_seconds=3.0, max_seconds=12.0)
        except Exception as exc:
            validation = {"ok": False, "error": str(exc)[:200]}

        meta = {
            "true_ai_motion_synthesis": True,
            "full_body_walking": True,
            "lip_sync": True,
            "lip_sync_method": "kling_lipsync_audio_to_video",
            "motion_engine": "fal_kling_v3_pro_i2v_plus_lipsync",
            "preview_only": False,
            "acceptance_gate_genuine_walking": "PENDING_OWNER_VISUAL_REVIEW",
            "paid_provider_charges": True,
            "estimated_usd": estimated,
            "budget_ceiling_usd": budget.get("budget_ceiling_usd"),
            "i2v_task_id": i2v.get("task_id"),
            "lipsync_task_id": lipsync.get("task_id"),
            "provider_models": {
                "i2v": i2v.get("model"),
                "lipsync": lipsync.get("model"),
            },
            "narration": narration,
            "validation": validation,
            "publish_ready": False,
            "external_publishing": False,
            "quality_state": "OWNER_REVIEW_REQUIRED",
            "allow_existing_credits": True,
            "purchases_credits": False,
        }
        video_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="presenter_video",
            title="5s genuine Kling walking proof (owner review)",
            content=narration_script,
            status="GENERATED",
            metadata=meta,
            url=final_url,
        )
        from app.core.nova.creative_studio.genuine_motion import record_genuine_motion_spend

        spent_total = record_genuine_motion_spend(estimated)
        self._finish_job(
            job,
            status="GENERATED",
            message=(
                f"Genuine 5s Kling walking+lipsync saved (~${estimated:.2f} estimated). "
                "Owner visual review required. Not publish-ready."
            ),
            asset_ids=[video_asset.id],
            provider="fal_kling_v3",
        )
        project_meta = dict(project.metadata or {})
        project_meta["genuine_motion_last_proof"] = {
            "asset_id": video_asset.id,
            "estimated_usd": estimated,
            "cumulative_spent_usd": spent_total,
            "at": _now(),
            "url": final_url,
        }
        project.metadata = project_meta
        project.updated_at = _now()
        self.store.save_project(project)
        return {
            "status": "GENERATED",
            "job": job.as_dict(),
            "asset": video_asset.as_dict(),
            "url": final_url,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
            "true_ai_motion_synthesis": True,
            "full_body_walking": True,
            "lip_sync": True,
            "estimated_usd": estimated,
            "cumulative_spent_usd": spent_total,
            "budget": budget,
            "validation": validation,
            "publish_ready": False,
            "owner_review_required": True,
            "purchases_credits": False,
        }


    @serialized_media
    def assemble_genuine_walking_commercial_30s(
        self,
        owner_id: str,
        project_id: str,
        *,
        budget_ceiling_usd: float | None = None,
        script: str | None = None,
        dry_run: bool = False,
        allow_existing_credits: bool = False,
        presenter_image_path: str | None = None,
        poll_seconds: int = 300,
        resume_segments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """6×5s Kling v3 walk+lipsync segments concatenated into a 30s commercial.

        Hard budget gate; never purchases credits. Requires successful segment media
        before true_ai_motion_synthesis is set.
        """
        from pathlib import Path as _Path

        from app.core.nova.creative_studio.genuine_motion import (
            DEFAULT_COMMERCIAL_SCRIPT_30S,
            GenuineMotionBudgetError,
            NEGATIVE_PROMPT,
            activate_genuine_motion_session_live,
            assert_budget_allows,
            commercial_script_segments,
            concat_segment_mp4s,
            estimate_kling_v3_i2v_usd,
            estimate_lipsync_usd,
            genuine_motion_readiness,
            restore_genuine_motion_session_live,
        )
        from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider, FalKlingV3VideoProvider
        from app.core.nova.creative_studio.walking_presenter import (
            WalkingPresenterError,
            synthesize_female_narration,
            validate_presenter_mp4,
        )

        project = self._project_or_404(owner_id, project_id)
        readiness = genuine_motion_readiness()
        segments_plan = commercial_script_segments(
            script or DEFAULT_COMMERCIAL_SCRIPT_30S, segment_count=6
        )
        est_i2v = round(len(segments_plan) * estimate_kling_v3_i2v_usd(duration_seconds=5), 4)
        est_lip = estimate_lipsync_usd(clip_count=len(segments_plan))
        estimated = round(est_i2v + est_lip, 4)
        try:
            budget = assert_budget_allows(estimated, ceiling_usd=budget_ceiling_usd)
        except GenuineMotionBudgetError as exc:
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc

        live_ok = bool(readiness.get("live_ready")) or (
            bool(allow_existing_credits)
            and bool(readiness.get("fal_key_present"))
            and budget.get("allowed") is True
        )
        if dry_run or not live_ok:
            return {
                "status": "BLOCKED" if not live_ok else "DRY_RUN",
                "dry_run": True,
                "estimated_usd": estimated,
                "budget": budget,
                "readiness": readiness,
                "segments_planned": len(segments_plan),
                "true_ai_motion_synthesis": False,
                "message": readiness.get("blocker")
                or "Dry run only — raise the dollar ceiling and enable existing-credits session.",
                "purchases_credits": False,
                "publish": False,
                "minimum_additional_credit_usd_if_unfunded": estimated,
            }

        presenter_image = None
        if presenter_image_path:
            candidate = _Path(str(presenter_image_path))
            if candidate.is_file():
                presenter_image = candidate
        if presenter_image is None:
            presenter_image = self._resolve_genova_presenter_image(owner_id, project_id)
        if presenter_image is None:
            raise CreativeStudioError(
                "PRESENTER_IMAGE_REQUIRED",
                "Genuine 30s commercial needs a Genova/full-body presenter still.",
                http_status=422,
            )

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = new_id("g30").split("_", 1)[-1]
        job = self._start_job(owner_id, project_id, "genuine_walking_commercial_30s")
        session_env = activate_genuine_motion_session_live() if allow_existing_credits else {}
        resume_by_index = {
            int(row.get("index")): row
            for row in (resume_segments or [])
            if isinstance(row, dict) and row.get("index") is not None
        }
        segment_locals: list[_Path] = []
        segment_meta: list[dict[str, Any]] = []
        try:
            i2v_provider = FalKlingV3VideoProvider()
            lip_provider = FalKlingLipSyncProvider()
            for plan in segments_plan:
                index = int(plan["index"])
                progress = 0.05 + (index / max(1, len(segments_plan))) * 0.85
                self._progress_job(
                    job,
                    progress=progress,
                    message=f"Segment {index + 1}/{len(segments_plan)}: Kling walk + lipsync…",
                )
                resumed = resume_by_index.get(index) or {}
                audio_mp3 = output_dir / f"nova-genuine-30s-narration-{token}-{index}.mp3"
                narration = synthesize_female_narration(
                    str(plan["narration"]),
                    audio_mp3,
                    voice="en-US-JennyNeural",
                    rate="+0%",
                )
                i2v = i2v_provider.generate(
                    brief={
                        "prompt_image_url": str(presenter_image),
                        "prompt_text": str(plan["motion_prompt"]),
                        "negative_prompt": NEGATIVE_PROMPT,
                        "duration_seconds": 5,
                        "generate_audio": False,
                        "resume_task_id": resumed.get("resume_i2v_task_id"),
                        "poll_seconds": max(60, int(poll_seconds or 300)),
                    }
                )
                if i2v.get("status") == "PROCESSING":
                    self._finish_job(
                        job,
                        status="PROCESSING",
                        message=str(i2v.get("message") or f"Segment {index} still processing"),
                        asset_ids=[],
                        provider="fal_kling_v3",
                    )
                    return {
                        "status": "PROCESSING",
                        "stage": "image_to_video",
                        "segment_index": index,
                        "task_id": i2v.get("task_id"),
                        "job": job.as_dict(),
                        "estimated_usd": estimated,
                        "budget": budget,
                        "completed_segments": segment_meta,
                        "resume_segments": segment_meta
                        + [
                            {
                                "index": index,
                                "resume_i2v_task_id": i2v.get("task_id"),
                            }
                        ],
                        "true_ai_motion_synthesis": False,
                    }
                if i2v.get("status") != "GENERATED" or not i2v.get("url"):
                    message = str(i2v.get("message") or f"Segment {index} Kling v3 failed")
                    self._finish_job(job, status="ERROR", message=message, asset_ids=[], provider="fal_kling_v3")
                    needs_credits = "needs credits" in message.lower() or "402" in message
                    remaining = round(
                        estimate_kling_v3_i2v_usd(duration_seconds=5)
                        + estimate_lipsync_usd(clip_count=1),
                        4,
                    )
                    raise CreativeStudioError(
                        "GENUINE_I2V_NEEDS_CREDITS" if needs_credits else "GENUINE_I2V_FAILED",
                        (
                            f"{message} Exact minimum additional credit for this segment: "
                            f"${remaining:.2f} USD (planning). No top-up performed."
                            if needs_credits
                            else message
                        ),
                        http_status=402 if needs_credits else 422,
                    )

                lipsync = lip_provider.generate_lipsync(
                    video_url=str(i2v.get("provider_video_url") or i2v.get("url")),
                    audio_url=str(audio_mp3),
                    resume_task_id=resumed.get("resume_lipsync_task_id"),
                    poll_seconds=max(90, int(poll_seconds or 300)),
                )
                if lipsync.get("status") == "PROCESSING":
                    self._finish_job(
                        job,
                        status="PROCESSING",
                        message=str(lipsync.get("message") or f"Segment {index} lipsync processing"),
                        asset_ids=[],
                        provider="fal_kling_lipsync",
                    )
                    return {
                        "status": "PROCESSING",
                        "stage": "lipsync",
                        "segment_index": index,
                        "task_id": lipsync.get("task_id"),
                        "job": job.as_dict(),
                        "estimated_usd": estimated,
                        "budget": budget,
                        "completed_segments": segment_meta,
                        "resume_segments": segment_meta
                        + [
                            {
                                "index": index,
                                "resume_i2v_task_id": i2v.get("task_id"),
                                "resume_lipsync_task_id": lipsync.get("task_id"),
                            }
                        ],
                        "true_ai_motion_synthesis": False,
                    }
                if lipsync.get("status") != "GENERATED" or not lipsync.get("url"):
                    message = str(lipsync.get("message") or f"Segment {index} lipsync failed")
                    self._finish_job(
                        job, status="ERROR", message=message, asset_ids=[], provider="fal_kling_lipsync"
                    )
                    needs_credits = "needs credits" in message.lower() or "402" in message
                    raise CreativeStudioError(
                        "GENUINE_LIPSYNC_NEEDS_CREDITS" if needs_credits else "GENUINE_LIPSYNC_FAILED",
                        (
                            f"{message} Exact minimum additional credit for lipsync: "
                            f"${estimate_lipsync_usd(clip_count=1):.2f} USD (planning). No top-up performed."
                            if needs_credits
                            else message
                        ),
                        http_status=402 if needs_credits else 422,
                    )

                local = _resolve_creative_media_url(str(lipsync.get("url")))
                if local is None or not local.is_file():
                    self._finish_job(
                        job,
                        status="ERROR",
                        message=f"Segment {index} media missing on disk",
                        asset_ids=[],
                        provider="fal_kling_lipsync",
                    )
                    raise CreativeStudioError(
                        "GENUINE_MEDIA_MISSING",
                        f"Segment {index} Kling output was not saved locally.",
                        http_status=422,
                    )
                segment_locals.append(local)
                segment_meta.append(
                    {
                        "index": index,
                        "url": lipsync.get("url"),
                        "i2v_task_id": i2v.get("task_id"),
                        "lipsync_task_id": lipsync.get("task_id"),
                        "narration": narration,
                        "beat": plan.get("beat"),
                    }
                )

            self._progress_job(job, progress=0.92, message="Concatenating six lipsync segments…")
            final_name = f"nova-genuine-30s-{token}.mp4"
            final_path = output_dir / final_name
            try:
                concat_info = concat_segment_mp4s(segment_locals, output_mp4=final_path)
            except WalkingPresenterError as exc:
                self._finish_job(job, status="ERROR", message=exc.message, asset_ids=[], provider="nova_ffmpeg_concat")
                raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc

            try:
                validation = validate_presenter_mp4(final_path, min_seconds=25.0, max_seconds=40.0)
            except Exception as exc:
                validation = {"ok": False, "error": str(exc)[:200]}

            final_url = f"{public_prefix}/{final_name}"
            meta = {
                "true_ai_motion_synthesis": True,
                "full_body_walking": True,
                "lip_sync": True,
                "lip_sync_method": "kling_lipsync_audio_to_video",
                "motion_engine": "fal_kling_v3_pro_i2v_plus_lipsync_30s",
                "preview_only": False,
                "acceptance_gate_genuine_walking": "PENDING_OWNER_VISUAL_REVIEW",
                "paid_provider_charges": True,
                "estimated_usd": estimated,
                "budget_ceiling_usd": budget.get("budget_ceiling_usd"),
                "segments": segment_meta,
                "concat": concat_info,
                "validation": validation,
                "publish_ready": False,
                "external_publishing": False,
                "quality_state": "OWNER_REVIEW_REQUIRED",
                "purchases_credits": False,
            }
            video_asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="presenter_video",
                title="30s genuine Kling walking commercial (owner review)",
                content=" ".join(str(plan["narration"]) for plan in segments_plan),
                status="GENERATED",
                metadata=meta,
                url=final_url,
            )
            from app.core.nova.creative_studio.genuine_motion import record_genuine_motion_spend

            spent_total = record_genuine_motion_spend(estimated)
            self._finish_job(
                job,
                status="GENERATED",
                message=(
                    f"Genuine 30s Kling walking+lipsync commercial saved (~${estimated:.2f} estimated). "
                    "Owner visual review required. Not publish-ready."
                ),
                asset_ids=[video_asset.id],
                provider="fal_kling_v3",
            )
            project_meta = dict(project.metadata or {})
            project_meta["genuine_motion_last_commercial_30s"] = {
                "asset_id": video_asset.id,
                "estimated_usd": estimated,
                "cumulative_spent_usd": spent_total,
                "at": _now(),
                "url": final_url,
            }
            project.metadata = project_meta
            project.updated_at = _now()
            self.store.save_project(project)
            return {
                "status": "GENERATED",
                "job": job.as_dict(),
                "asset": video_asset.as_dict(),
                "url": final_url,
                "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
                "true_ai_motion_synthesis": True,
                "full_body_walking": True,
                "lip_sync": True,
                "estimated_usd": estimated,
                "cumulative_spent_usd": spent_total,
                "budget": budget,
                "segments": segment_meta,
                "validation": validation,
                "publish_ready": False,
                "owner_review_required": True,
                "purchases_credits": False,
            }
        finally:
            if session_env:
                restore_genuine_motion_session_live(session_env)


    def _selected_presenter_script(self, owner_id: str, project_id: str) -> Any:
        assets = self.store.list_assets(project_id, owner_id)
        project = self._project_or_404(owner_id, project_id)
        presenter_scripts = [
            asset
            for asset in assets
            if asset.kind == "presenter_script"
            and str(asset.status or "").upper() == "GENERATED"
            and str(asset.content or "").strip()
        ]
        latest = None
        approved_id = str((project.metadata or {}).get("approved_presenter_script_asset_id") or "").strip()
        if approved_id:
            latest = next((asset for asset in presenter_scripts if asset.id == approved_id), None)
        if latest is None:
            selected = [
                asset
                for asset in presenter_scripts
                if (asset.metadata or {}).get("selected_for_production") is True
                or (asset.metadata or {}).get("owner_approved") is True
            ]
            if selected:
                latest = selected[-1]
        if latest is None and presenter_scripts:
            latest = presenter_scripts[-1]
        return latest

    def _customer_script_text(self, owner_id: str, project_id: str) -> str:
        latest = self._selected_presenter_script(owner_id, project_id)
        if latest is None:
            return ""
        return str(latest.content or "").strip()

    @serialized_media
    def _resolve_walking_commercial_script(
        self,
        owner_id: str,
        project_id: str,
        scenes: list[Any],
    ) -> dict[str, Any]:
        """Select narration for free walking assemble with explicit precedence.

        Precedence (owner acceptance evidence 2026-12-14):
        1. Latest GENERATED ``presenter_script`` asset content (owner-approved copy)
        2. Storyboard scene voiceover/subtitle join (legacy fallback)

        Returns the same text for TTS, captions, and saved asset ``content`` so
        metadata cannot diverge from audio. Does not rewrite "AMICOR AI" branding.
        """
        from app.core.nova.creative_studio.walking_presenter import script_from_scenes

        assets = self.store.list_assets(project_id, owner_id)
        project = self._project_or_404(owner_id, project_id)
        presenter_scripts = [
            asset
            for asset in assets
            if asset.kind == "presenter_script"
            and str(asset.status or "").upper() == "GENERATED"
            and str(asset.content or "").strip()
        ]
        # Prefer explicitly selected/approved script, else latest GENERATED.
        latest = None
        approved_id = str((project.metadata or {}).get("approved_presenter_script_asset_id") or "").strip()
        if approved_id:
            latest = next((asset for asset in presenter_scripts if asset.id == approved_id), None)
        if latest is None:
            selected = [
                asset
                for asset in presenter_scripts
                if (asset.metadata or {}).get("selected_for_production") is True
                or (asset.metadata or {}).get("owner_approved") is True
            ]
            if selected:
                latest = selected[-1]
        if latest is None and presenter_scripts:
            # list_assets is created_at ascending — last entry is the latest saved script.
            latest = presenter_scripts[-1]
        if latest is not None:
            text = _ensure_complete_spoken_sentences(str(latest.content or "").strip())
            storyboard_text = ""
            try:
                storyboard_text = script_from_scenes(
                    [scene.as_dict() if hasattr(scene, "as_dict") else dict(scene) for scene in scenes]
                )
            except Exception:
                storyboard_text = ""
            return {
                "script": text,
                "script_source": "presenter_script",
                "script_asset_id": latest.id,
                "approved_presenter_script_used": True,
                "storyboard_script_diverged": bool(
                    storyboard_text
                    and " ".join(storyboard_text.split()).casefold()
                    != " ".join(text.split()).casefold()
                ),
            }

        scene_dicts = [
            scene.as_dict() if hasattr(scene, "as_dict") else dict(scene) for scene in scenes
        ]
        text = _ensure_complete_spoken_sentences(script_from_scenes(scene_dicts))
        return {
            "script": text,
            "script_source": "storyboard_scenes",
            "script_asset_id": None,
            "approved_presenter_script_used": False,
            "storyboard_script_diverged": False,
        }


    def render_walking_presenter_proof(
        self,
        owner_id: str,
        project_id: str,
        *,
        script: str | None = None,
        voice: str | None = None,
    ) -> dict[str, Any]:
        """Issue #351/#700: 5–6s presenter preview MP4 with narration and captions.

        Static Genova plate or illustrated preview only — not genuine photoreal walking.
        No fal/Kling/D-ID/OpenAI calls and no credit purchases.
        """
        from app.core.nova.creative_studio.walking_presenter import (
            DEFAULT_SCRIPT,
            DEFAULT_VOICE,
            WalkingPresenterError,
            render_walking_presenter,
        )

        self._project_or_404(owner_id, project_id)
        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = new_id("walk").split("_", 1)[-1]
        output_path = output_dir / f"nova-walk-presenter-{token}.mp4"
        presenter_image = self._resolve_genova_presenter_image(owner_id, project_id)
        job = self._start_job(owner_id, project_id, "walking_presenter_proof")
        try:
            rendered = render_walking_presenter(
                output_mp4=output_path,
                script=script or DEFAULT_SCRIPT,
                voice=voice or DEFAULT_VOICE,
                license_status=self._project_voice_license(owner_id, project_id),
                presenter_image=presenter_image,
            )
        except WalkingPresenterError as exc:
            self._finish_job(
                job,
                status="ERROR",
                message=exc.message,
                asset_ids=[],
                provider="nova_walking_presenter",
            )
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc
        except Exception as exc:
            self._finish_job(
                job,
                status="ERROR",
                message=str(exc)[:500],
                asset_ids=[],
                provider="nova_walking_presenter",
            )
            raise CreativeStudioError("WALKING_PRESENTER_FAILED", str(exc)[:500], http_status=422) from exc

        if not (rendered.get("validation") or {}).get("ok"):
            self._finish_job(
                job,
                status="ERROR",
                message="Walking presenter failed automated H.264/AAC duration validation.",
                asset_ids=[],
                provider="nova_walking_presenter",
            )
            raise CreativeStudioError(
                "WALKING_PRESENTER_VALIDATION_FAILED",
                "Rendered file did not pass 5–6s H.264/AAC validation.",
                http_status=422,
            )

        public_url = public_prefix + "/" + output_path.name
        audio_url = public_prefix + "/" + output_path.with_suffix(".wav").name
        subtitle_url = public_prefix + "/" + output_path.with_suffix(".srt").name
        audio_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="audio",
            title="Walking presenter narration",
            content=rendered.get("script") or "",
            status="GENERATED",
            metadata={
                "provider_result": rendered.get("narration") or {},
                "paid_provider_charges": False,
                "lip_sync": False,
                "natural_female_voice": True,
            },
            url=audio_url,
        )
        video_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="presenter_video",
            title="5s presenter preview (static/illustrated — not genuine walking)",
            content=rendered.get("script") or "",
            status="GENERATED",
            metadata={
                **{key: value for key, value in rendered.items() if key not in {"subtitle_path", "audio_path"}},
                "subtitle_url": subtitle_url,
                "body_lipsync": False,
                "lip_sync": False,
                "full_body_walking": False,
                "true_ai_motion_synthesis": False,
                "preview_only": True,
                "captions_burned_in": True,
                "quality_state": "PREVIEW_ONLY",
                "publish_ready": False,
                "external_publishing": False,
            },
            url=public_url,
        )
        visual_mode = str(rendered.get("visual_mode") or "illustrated_fallback")
        self._finish_job(
            job,
            status="GENERATED",
            message=(
                f"Presenter preview ready at {rendered['duration_seconds']}s ({visual_mode}). "
                "Static plate or illustrated preview with narration and captions — "
                "NOT certified as genuine photoreal walking or lip sync. No paid provider charged."
            ),
            asset_ids=[video_asset.id, audio_asset.id],
            provider="nova_walking_presenter",
        )
        return {
            "job": job.as_dict(),
            "asset": video_asset.as_dict(),
            "audio": audio_asset.as_dict(),
            "url": public_url,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
            "audio_download_url": f"/api/nova/creative/projects/{project_id}/assets/{audio_asset.id}/file",
            "poll_url": f"/api/nova/creative/projects/{project_id}/jobs/{job.id}",
            "lip_sync": False,
            "full_body_walking": False,
            "genuine_motion_certified": False,
            "preview_only": True,
            "render_mode": "local_walking_presenter_lipsync",
            "milestone": "5s_walking_presenter",
            "visual_mode": visual_mode,
            "illustrated_fallback": rendered.get("illustrated_fallback"),
            "genova_photoreal_plate": rendered.get("genova_photoreal_plate"),
            "motion_engine": rendered.get("motion_engine"),
            "true_ai_motion_synthesis": False,
            "acceptance_gate_genuine_walking": "FAIL",
            "paid_motion_blocker": rendered.get("paid_motion_blocker"),
            "validation": rendered.get("validation"),
            "license_status": (rendered.get("narration") or {}).get("license_status") or "AMBER",
            "paid_provider_charges": False,
            "publish_ready": False,
            "owner_review_required": True,
        }

    def render_walking_commercial_30s(
        self, owner_id: str, project_id: str, *, organization_id: str | None = None
    ) -> dict[str, Any]:
        """Back-compat: 30s free walking commercial."""
        return self.render_walking_commercial(
            owner_id, project_id, duration_seconds=30, organization_id=organization_id
        )

    @serialized_media
    def render_walking_commercial(
        self,
        owner_id: str,
        project_id: str,
        *,
        duration_seconds: int = 30,
        organization_id: str | None = None,
        speech_rate: str | None = None,
        presenter: str | None = None,
        voice: str | None = None,
        background: str | None = None,
        products: list[str] | None = None,
        background_asset_id: str | None = None,
        product_asset_id: str | None = None,
        presenter_asset_id: str | None = None,
        presenter_image_rights: bool = False,
        job: GenerationJob | None = None,
    ) -> dict[str, Any]:
        """15/30/60s H.264/AAC commercial from the saved script. No paid provider spend.

        When the local commercial voices are installed, the studio renders a new
        file. Stored Crystal cuts are not delivered as a new production.
        """
        from app.core.nova.creative_studio.creative_ops_report import (
            build_creative_status_strip,
            store_creative_ops_report,
        )
        from app.core.nova.creative_studio.interactive_commercial import interactive_commercial_pack
        from app.core.nova.creative_studio.walking_presenter import (
            WalkingPresenterError,
            reject_legacy_override,
            render_walking_commercial,
            spoken_matches_selected_script,
        )

        try:
            seconds = int(duration_seconds)
        except (TypeError, ValueError) as exc:
            raise CreativeStudioError("DURATION_INVALID", "Duration must be 15, 30, or 60.", http_status=422) from exc
        if seconds not in {15, 30, 60}:
            raise CreativeStudioError("DURATION_INVALID", "Duration must be 15, 30, or 60.", http_status=422)

        project = self._project_or_404(owner_id, project_id)
        scenes = self.store.list_scenes(project_id, owner_id)
        if not scenes:
            raise CreativeStudioError("STORYBOARD_REQUIRED", "Generate the storyboard first.", http_status=422)
        script_selection = self._resolve_walking_commercial_script(owner_id, project_id, scenes)
        selected_script = str(script_selection.get("script") or "").strip()
        if not selected_script:
            raise CreativeStudioError(
                "SCRIPT_REQUIRED",
                "Save an approved presenter script or generate the storyboard before walking assemble.",
                http_status=422,
            )
        from app.core.nova.creative_studio.customer_commercial import (
            existing_asset_engine_available,
            normalize_speech_rate,
        )

        chosen_rate = normalize_speech_rate(
            speech_rate or (project.metadata or {}).get("narration_rate") or "natural"
        )
        from commercial.production.narration import narration_blockers

        if not narration_blockers(voice or "female"):
            return self._render_local_studio_commercial(
                owner_id,
                project_id,
                project=project,
                selected_script=self._customer_script_text(owner_id, project_id) or selected_script,
                script_selection=script_selection,
                speech_rate=chosen_rate,
                seconds=seconds,
                presenter=presenter or "original-avery",
                voice=voice or "female",
                background=background or "studio",
                products=products,
                organization_id=organization_id,
                background_asset_id=background_asset_id,
                product_asset_id=product_asset_id,
                presenter_asset_id=presenter_asset_id,
                presenter_image_rights=presenter_image_rights,
                job=job,
            )
        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = new_id(f"promo{seconds}").split("_", 1)[-1]
        output_path = output_dir / f"nova-walk-commercial-{seconds}s-{token}.mp4"
        presenter_image = self._resolve_genova_presenter_image(owner_id, project_id)
        job = self._start_job(owner_id, project_id, f"walking_commercial_{seconds}s")
        try:
            # Pass explicit script so TTS/captions/metadata share one approved source.
            # Scenes remain for storyboard presence checks only when presenter_script wins.
            rendered = render_walking_commercial(
                output_mp4=output_path,
                duration_seconds=seconds,
                scenes=[scene.as_dict() for scene in scenes],
                script=selected_script,
                license_status=self._project_voice_license(owner_id, project_id),
                presenter_image=presenter_image,
                preserve_full_script=bool(script_selection.get("approved_presenter_script_used")),
            )
        except WalkingPresenterError as exc:
            self._finish_job(job, status="ERROR", message=exc.message, asset_ids=[], provider="nova_walking_commercial")
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc
        except Exception as exc:
            self._finish_job(job, status="ERROR", message=str(exc)[:500], asset_ids=[], provider="nova_walking_commercial")
            raise CreativeStudioError("WALKING_COMMERCIAL_FAILED", str(exc)[:500], http_status=422) from exc

        if not (rendered.get("validation") or {}).get("ok"):
            self._finish_job(
                job,
                status="ERROR",
                message=f"{seconds}s walking commercial failed H.264/AAC duration validation.",
                asset_ids=[],
                provider="nova_walking_commercial",
            )
            raise CreativeStudioError(
                "WALKING_COMMERCIAL_VALIDATION_FAILED",
                f"Rendered file did not pass {seconds}s H.264/AAC validation.",
                http_status=422,
            )

        # Gate on the actual TTS spoken string when an approved presenter script was selected.
        spoken_text = str((rendered.get("narration") or {}).get("spoken_script") or "")
        if script_selection.get("approved_presenter_script_used"):
            override_code = reject_legacy_override(spoken_text or rendered.get("script"), selected_script)
            matches = spoken_matches_selected_script(spoken_text or rendered.get("script"), selected_script)
            trimmed = bool(rendered.get("script_trimmed"))
            if override_code is not None or not matches or trimmed:
                detail = (
                    "Spoken narration does not match the selected presenter script. "
                    "Rebuild after confirming the active project holds the AMICOR AI script; "
                    "legacy storyboard/Operations Agent audio was rejected."
                )
                self._finish_job(
                    job,
                    status="ERROR",
                    message=detail,
                    asset_ids=[],
                    provider="nova_walking_commercial",
                )
                for side in (output_path, output_path.with_suffix(".wav"), output_path.with_suffix(".srt")):
                    try:
                        if side.is_file():
                            side.unlink()
                    except OSError:
                        pass
                raise CreativeStudioError(override_code or "NARRATION_MISMATCH", detail, http_status=422)

        # Keep asset content aligned to the selected script (not a stale storyboard join).
        synced_script = str(rendered.get("script") or selected_script)
        pipeline = rendered.get("pipeline_verify") or (rendered.get("validation") or {}).get("pipeline_verify") or {}
        speech_complete = (
            bool(pipeline.get("speech_complete", True))
            and not bool(pipeline.get("speech_truncated"))
            and not bool(rendered.get("script_trimmed"))
        )
        prior_interactive = (project.metadata or {}).get("interactive_commercial")
        if isinstance(prior_interactive, dict) and prior_interactive.get("overlays"):
            click = prior_interactive
        else:
            click = interactive_commercial_pack(str(project.platform or "TikTok"))
        public_url = public_prefix + "/" + output_path.name
        audio_url = public_prefix + "/" + output_path.with_suffix(".wav").name
        subtitle_url = public_prefix + "/" + output_path.with_suffix(".srt").name
        script_meta = {
            "script_source": script_selection.get("script_source"),
            "script_asset_id": script_selection.get("script_asset_id"),
            "approved_presenter_script_used": bool(script_selection.get("approved_presenter_script_used")),
            "storyboard_script_diverged": bool(script_selection.get("storyboard_script_diverged")),
            "script_matches_selected": bool(
                not script_selection.get("approved_presenter_script_used")
                or spoken_matches_selected_script(
                    spoken_text or synced_script, selected_script
                )
            ),
            "speech_complete": speech_complete,
            "speech_truncated": bool(pipeline.get("speech_truncated")) or bool(rendered.get("script_trimmed")),
            "script_trimmed": bool(rendered.get("script_trimmed")),
        }
        audio_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="audio",
            title=f"{seconds}s walking commercial narration",
            content=synced_script,
            status="GENERATED",
            metadata={
                "provider_result": rendered.get("narration") or {},
                "paid_provider_charges": False,
                "lip_sync": False,
                "natural_female_voice": True,
                **script_meta,
            },
            url=audio_url,
        )
        video_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="video",
            title=f"{seconds}s AMICOR presenter preview (not genuine walking)",
            content=synced_script,
            status="GENERATED",
            metadata={
                "final_promo": True,
                **{key: value for key, value in rendered.items() if key not in {"subtitle_path", "audio_path"}},
                "subtitle_url": subtitle_url,
                "click_destination": click,
                "body_lipsync": False,
                "lip_sync": False,
                "full_body_walking": False,
                "true_ai_motion_synthesis": False,
                "preview_only": True,
                "external_publishing": False,
                "quality_state": "PREVIEW_ONLY",
                **script_meta,
            },
            url=public_url,
        )
        visual_mode = str(rendered.get("visual_mode") or "illustrated_fallback")
        self._finish_job(
            job,
            status="GENERATED",
            message=(
                f"{seconds}s presenter preview ready at {rendered['duration_seconds']}s "
                f"({visual_mode}). Downloadable H.264/AAC with narration and captions. "
                "NOT certified as genuine photoreal walking or lip sync. "
                "No paid provider was charged. Genuine-motion acceptance remains FAIL."
            ),
            asset_ids=[video_asset.id, audio_asset.id],
            provider="nova_walking_commercial",
        )
        try:
            store_creative_ops_report(
                organization_id,
                {
                    **build_creative_status_strip(),
                    "last_job": job.as_dict(),
                    "last_asset_id": video_asset.id,
                    "last_duration_seconds": seconds,
                },
            )
        except Exception:
            pass
        owner_preview = self.create_owner_preview_link(owner_id, project_id, video_asset.id)
        return {
            "job": job.as_dict(),
            "asset": video_asset.as_dict(),
            "audio": audio_asset.as_dict(),
            "url": public_url,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
            "audio_download_url": f"/api/nova/creative/projects/{project_id}/assets/{audio_asset.id}/file",
            "owner_preview": owner_preview,
            "poll_url": f"/api/nova/creative/projects/{project_id}/jobs/{job.id}",
            "lip_sync": False,
            "full_body_walking": False,
            "genuine_motion_certified": False,
            "preview_only": True,
            "render_mode": f"local_walking_commercial_{seconds}s",
            "milestone": f"{seconds}s_walking_commercial",
            "visual_mode": visual_mode,
            "illustrated_fallback": rendered.get("illustrated_fallback"),
            "genova_photoreal_plate": rendered.get("genova_photoreal_plate"),
            "motion_engine": rendered.get("motion_engine"),
            "true_ai_motion_synthesis": False,
            "acceptance_gate_genuine_walking": "FAIL",
            "paid_motion_blocker": rendered.get("paid_motion_blocker"),
            "validation": rendered.get("validation"),
            "license_status": rendered.get("license_status") or "AMBER",
            "paid_provider_charges": False,
            "mobile_download_ready": True,
            "publish_ready": False,
            "owner_review_required": True,
            "duration_target": seconds,
            "script": synced_script,
            "script_source": script_selection.get("script_source"),
            "script_asset_id": script_selection.get("script_asset_id"),
            "approved_presenter_script_used": bool(script_selection.get("approved_presenter_script_used")),
            "storyboard_script_diverged": bool(script_selection.get("storyboard_script_diverged")),
            "speech_complete": speech_complete,
            "speech_truncated": bool(pipeline.get("speech_truncated")),
        }

    def _deliver_crystal_owner_review(
        self,
        owner_id: str,
        project_id: str,
        *,
        project: Any,
        selected_script: str,
        script_selection: dict[str, Any],
        source: Path,
        seconds: int,
    ) -> dict[str, Any]:
        """Deliver the recovered Crystal review commercial without opening public release."""
        import hashlib
        import shutil

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        job = self._start_job(owner_id, project_id, f"walking_commercial_{seconds}s")
        token = new_id(f"crystal{seconds}").split("_", 1)[-1]
        output_path = output_dir / f"nova-crystal-commercial-{seconds}s-{token}.mp4"
        shutil.copy2(source, output_path)
        digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
        public_url = public_prefix + "/" + output_path.name
        video_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="video",
            title=f"{seconds}s Crystal owner-review commercial",
            content=selected_script,
            status="GENERATED",
            metadata={
                "final_promo": True,
                "render_mode": f"crystal_owner_review_{seconds}s",
                "duration_seconds": float(seconds),
                "commercial_sha256": digest,
                "script_source": script_selection.get("script_source"),
                "cta_url": "https://getamicor.com",
                "lip_sync": seconds == 30,
                "full_body_walking": True,
                "existing_asset_footage": True,
                "preview_only": True,
                "paid_provider_charges": False,
                "quality_state": "OWNER_REVIEW",
                "commercial_complete": False,
                "publish_ready": False,
            },
            url=public_url,
        )
        self._finish_job(
            job,
            status="GENERATED",
            message=f"{seconds}s Crystal owner-review commercial is ready. Public release stays closed.",
            asset_ids=[video_asset.id],
            provider="crystal_owner_review",
        )
        return {
            "job": job.as_dict(),
            "asset": video_asset.as_dict(),
            "url": public_url,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
            "lip_sync": seconds == 30,
            "full_body_walking": True,
            "preview_only": True,
            "render_mode": f"crystal_owner_review_{seconds}s",
            "paid_provider_charges": False,
            "mobile_download_ready": True,
            "publish_ready": False,
            "owner_review_required": True,
            "commercial_complete": False,
            "duration_target": seconds,
            "script": selected_script,
            "cta_url": "https://getamicor.com",
            "validation": {"ok": True, "duration_seconds": float(seconds)},
        }

    def _render_local_studio_commercial(
        self,
        owner_id: str,
        project_id: str,
        *,
        project: Any,
        selected_script: str,
        script_selection: dict[str, Any],
        speech_rate: str,
        seconds: int,
        presenter: str,
        voice: str,
        background: str,
        products: list[str] | None,
        organization_id: str | None,
        background_asset_id: str | None = None,
        product_asset_id: str | None = None,
        presenter_asset_id: str | None = None,
        presenter_image_rights: bool = False,
        job: GenerationJob | None = None,
    ) -> dict[str, Any]:
        """Render a new commercial from the saved script. Stored Crystal cuts are not reused."""
        import shutil
        import sys

        repo = Path(__file__).resolve().parents[5]
        if str(repo) not in sys.path:
            sys.path.insert(0, str(repo))
        from commercial.production.engine import ProductionError, render_production
        from commercial.production.styles import style_for_presenter

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        if job is None:
            job = self._start_job(owner_id, project_id, f"walking_commercial_{seconds}s")
        else:
            self._progress_job(job, progress=0.05, message="Starting the local commercial render.")
        job_dir = Path(os.environ.get("NOVA_CREATIVE_JOBS_ROOT", "/tmp/nova-creative-jobs")) / job.id
        try:
            style = style_for_presenter(presenter)
            background_image = self._customer_image_path(owner_id, project_id, background_asset_id, "customer_background")
            product_image = self._customer_image_path(owner_id, project_id, product_asset_id, "customer_product")
            presenter_image = None
            if presenter_asset_id:
                if not presenter_image_rights:
                    raise CreativeStudioError(
                        "PRESENTER_RIGHTS_REQUIRED",
                        "Confirm you have commercial rights to the presenter image before using it.",
                        http_status=422,
                    )
                presenter_image = self._customer_image_path(owner_id, project_id, presenter_asset_id, "customer_presenter")
            produced = render_production(
                job_dir=job_dir,
                script=selected_script,
                voice=voice,
                speech_rate=speech_rate,
                presenter=presenter,
                style=style,
                products=products,
                duration_seconds=float(seconds),
                background=background,
                require_ready=False,
                background_image=background_image,
                product_image=product_image,
                presenter_image=presenter_image,
            )
            token = new_id(f"studio{seconds}").split("_", 1)[-1]
            output_path = output_dir / f"nova-studio-commercial-{seconds}s-{token}.mp4"
            shutil.copy2(produced["commercial"], output_path)
            self._write_commercial_srt(output_path.with_suffix(".srt"), produced.get("lines") or [])
            public_url = public_prefix + "/" + output_path.name
            license_status = self._project_voice_license(owner_id, project_id) or "AMBER"
            illustrated = presenter_image is None
            video_asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="video",
                title=f"{seconds}s AMICOR studio commercial",
                content=selected_script,
                status="GENERATED",
                metadata={
                    "final_promo": True,
                    "render_mode": f"local_studio_commercial_{seconds}s",
                    "duration_seconds": produced["validation"]["duration_seconds"],
                    "commercial_sha256": produced["sha256"],
                    "presenter": produced["presenter"],
                    "voice": produced["voice"],
                    "background": produced["background"],
                    "products_seen": produced["products_seen"],
                    "stage_seconds": produced["stage_seconds"],
                    "script_source": script_selection.get("script_source"),
                    "cta_url": "https://getamicor.com",
                    "crystal_footage_used": False,
                    "stored_commercial_reused": False,
                    "lip_sync": False,
                    "viseme_sync": True,
                    "body_lipsync": False,
                    "full_body_walking": False,
                    "true_ai_motion_synthesis": False,
                    "genuine_motion_certified": False,
                    "preview_only": True,
                    "paid_provider_charges": False,
                    "quality_state": "OWNER_REVIEW",
                    "commercial_complete": False,
                    "publish_ready": False,
                    "illustrated_presenter": illustrated,
                    "customer_presenter_image": not illustrated,
                    "subtitle_url": public_prefix + "/" + output_path.with_suffix(".srt").name,
                    "captions_burned_in": True,
                    "license_status": license_status,
                },
                url=public_url,
            )
            self._finish_job(
                job,
                status="GENERATED",
                message=(
                    f"{seconds}s studio commercial rendered from the saved script. "
                    "Public release stays closed."
                ),
                asset_ids=[video_asset.id],
                provider="local_studio_commercial",
            )
            try:
                from app.core.nova.creative_studio.creative_ops_report import (
                    build_creative_status_strip,
                    store_creative_ops_report,
                )

                store_creative_ops_report(
                    organization_id,
                    {
                        **build_creative_status_strip(),
                        "last_job": job.as_dict(),
                        "last_asset_id": video_asset.id,
                        "last_duration_seconds": seconds,
                    },
                )
            except Exception:
                pass
            owner_preview = self.create_owner_preview_link(owner_id, project_id, video_asset.id)
            validation = dict(produced["validation"] or {})
            validation["ok"] = True
            return {
                "job": job.as_dict(),
                "asset": video_asset.as_dict(),
                "url": public_url,
                "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
                "owner_preview": owner_preview,
                "poll_url": f"/api/nova/creative/projects/{project_id}/jobs/{job.id}",
                "lip_sync": False,
                "viseme_sync": True,
                "full_body_walking": False,
                "genuine_motion_certified": False,
                "preview_only": True,
                "render_mode": f"local_studio_commercial_{seconds}s",
                "milestone": f"{seconds}s_walking_commercial",
                "true_ai_motion_synthesis": False,
                "acceptance_gate_genuine_walking": "FAIL",
                "paid_provider_charges": False,
                "mobile_download_ready": True,
                "publish_ready": False,
                "owner_review_required": True,
                "commercial_complete": False,
                "duration_target": seconds,
                "script": selected_script,
                "presenter": produced["presenter"],
                "voice": produced["voice"],
                "background": produced["background"],
                "products_seen": produced["products_seen"],
                "stage_seconds": produced["stage_seconds"],
                "sha256": produced["sha256"],
                "crystal_footage_used": False,
                "stored_commercial_reused": False,
                "cta_url": "https://getamicor.com",
                "license_status": license_status,
                "illustrated_presenter": illustrated,
                "validation": validation,
            }
        except CreativeStudioError as exc:
            self._finish_job(job, status="ERROR", message=exc.message[:500], asset_ids=[], provider="local_studio_commercial")
            raise
        except (ProductionError, ValueError) as exc:
            self._finish_job(job, status="ERROR", message=str(exc)[:500], asset_ids=[], provider="local_studio_commercial")
            raise CreativeStudioError("STUDIO_COMMERCIAL_FAILED", str(exc)[:500], http_status=422) from exc
        except Exception as exc:
            self._finish_job(job, status="ERROR", message=str(exc)[:500], asset_ids=[], provider="local_studio_commercial")
            raise CreativeStudioError("STUDIO_COMMERCIAL_FAILED", str(exc)[:500], http_status=422) from exc

    def _customer_image_path(
        self,
        owner_id: str,
        project_id: str,
        asset_id: str | None,
        kind: str,
    ) -> Path | None:
        if not asset_id:
            return None
        from app.core.nova.creative_studio.providers import _resolve_creative_media_url

        asset = next((row for row in self.store.list_assets(project_id, owner_id) if row.id == asset_id), None)
        if asset is None or asset.kind != kind:
            raise CreativeStudioError("NOT_FOUND", "Customer image was not found on this project.", http_status=404)
        path = _resolve_creative_media_url(asset.url)
        if path is None or not path.is_file():
            raise CreativeStudioError("NOT_FOUND", "Customer image file is missing.", http_status=404)
        return path

    def save_customer_image(
        self,
        owner_id: str,
        project_id: str,
        *,
        data: bytes,
        filename: str,
        kind: str,
    ) -> dict[str, Any]:
        """Store a customer background, product, or presenter image for this project only."""
        from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix

        self._project_or_404(owner_id, project_id)
        allowed = {"customer_background", "customer_product", "customer_presenter"}
        if kind not in allowed:
            raise CreativeStudioError("INVALID_INPUT", "Image kind must be background, product, or presenter.", http_status=422)
        if not data or len(data) > 8 * 1024 * 1024:
            raise CreativeStudioError("INVALID_INPUT", "Customer image must be between 1 byte and 8 MB.", http_status=422)
        suffix = Path(filename or "image.png").suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise CreativeStudioError("INVALID_INPUT", "Customer image must be PNG, JPEG, or WebP.", http_status=422)
        try:
            from PIL import Image
            import io

            with Image.open(io.BytesIO(data)) as image:
                image.load()
                if image.size[0] < 32 or image.size[1] < 32:
                    raise CreativeStudioError("INVALID_INPUT", "Customer image is too small.", http_status=422)
        except CreativeStudioError:
            raise
        except Exception as exc:
            raise CreativeStudioError("INVALID_INPUT", "Customer image could not be read.", http_status=422) from exc
        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = new_id("custimg").split("_", 1)[-1]
        stored = output_dir / f"nova-{kind}-{token}{suffix}"
        stored.write_bytes(data)
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind=kind,
            title=f"Customer {kind.replace('customer_', '')} image",
            content=filename or stored.name,
            status="GENERATED",
            metadata={"customer_supplied": True, "commercial_presenter_clearance": False},
            url=public_prefix + "/" + stored.name,
        )
        return {"asset": asset.as_dict(), "url": asset.url}

    def queue_studio_commercial(
        self,
        owner_id: str,
        project_id: str,
        request: dict[str, Any],
    ) -> dict[str, Any]:
        """Persist a commercial request and return immediately. The worker renders later."""
        self._project_or_404(owner_id, project_id)
        seconds = int(request.get("duration_seconds") or 30)
        if seconds not in {15, 30, 60}:
            raise CreativeStudioError("DURATION_INVALID", "Duration must be 15, 30, or 60.", http_status=422)
        job = GenerationJob(
            id=new_id("cjob"),
            project_id=project_id,
            owner_id=owner_id,
            kind=f"walking_commercial_{seconds}s",
            status="QUEUED",
            message="Commercial render queued.",
            provider="local_studio_commercial",
        )
        self.store.save_job(job)
        job_dir = Path(os.environ.get("NOVA_CREATIVE_JOBS_ROOT", "/tmp/nova-creative-jobs")) / job.id
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "request.json").write_text(json.dumps(request), encoding="utf-8")
        return {
            "job": job.as_dict(),
            "ready": False,
            "poll_url": f"/api/nova/creative/projects/{project_id}/jobs/{job.id}",
            "preview_only": True,
            "lip_sync": False,
            "paid_provider_charges": False,
        }

    def run_queued_studio_commercial(self, owner_id: str, project_id: str, job_id: str) -> dict[str, Any]:
        job = next((row for row in self.store.list_jobs(project_id, owner_id) if row.id == job_id), None)
        if job is None:
            raise CreativeStudioError("NOT_FOUND", "Job not found", http_status=404)
        request_path = Path(os.environ.get("NOVA_CREATIVE_JOBS_ROOT", "/tmp/nova-creative-jobs")) / job.id / "request.json"
        if not request_path.is_file():
            self._finish_job(job, status="ERROR", message="Queued commercial request is missing.", asset_ids=[], provider="local_studio_commercial")
            raise CreativeStudioError("STUDIO_COMMERCIAL_FAILED", "Queued commercial request is missing.", http_status=422)
        request = json.loads(request_path.read_text(encoding="utf-8"))
        return self.render_walking_commercial(
            owner_id,
            project_id,
            duration_seconds=int(request.get("duration_seconds") or 30),
            organization_id=request.get("organization_id"),
            speech_rate=request.get("speech_rate"),
            presenter=request.get("presenter"),
            voice=request.get("voice"),
            background=request.get("background"),
            products=request.get("products"),
            background_asset_id=request.get("background_asset_id"),
            product_asset_id=request.get("product_asset_id"),
            presenter_asset_id=request.get("presenter_asset_id"),
            presenter_image_rights=bool(request.get("presenter_image_rights")),
            job=job,
        )

    @staticmethod
    def _write_commercial_srt(path: Path, lines: list[dict[str, Any]]) -> None:
        def stamp(seconds: float) -> str:
            millis = max(0, int(round(float(seconds) * 1000)))
            hours, rem = divmod(millis, 3_600_000)
            minutes, rem = divmod(rem, 60_000)
            secs, milli = divmod(rem, 1000)
            return f"{hours:02d}:{minutes:02d}:{secs:02d},{milli:03d}"

        blocks = []
        for index, line in enumerate(lines, start=1):
            start = float(line.get("start") or 0)
            end = start + float(line.get("duration") or 0)
            blocks.append(f"{index}\n{stamp(start)} --> {stamp(end)}\n{str(line.get('text') or '').strip()}\n")
        path.write_text("\n".join(blocks), encoding="utf-8")

    def _render_existing_asset_commercial(
        self,
        owner_id: str,
        project_id: str,
        *,
        project: Any,
        selected_script: str,
        script_selection: dict[str, Any],
        speech_rate: str,
        organization_id: str | None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.customer_commercial import (
            copy_delivery,
            render_existing_asset_commercial,
        )
        from app.core.nova.creative_studio.interactive_commercial import interactive_commercial_pack

        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        job = self._start_job(owner_id, project_id, "walking_commercial_30s")
        try:
            produced = render_existing_asset_commercial(
                project_id=project_id,
                script=selected_script,
                speech_rate=speech_rate,
                cta_url="https://getamicor.com",
            )
            valid = bool(produced.get("audio_present")) and 28.0 <= float(produced.get("duration_seconds") or 0) <= 32.0
            if not valid:
                raise CreativeStudioError(
                    "WALKING_COMMERCIAL_VALIDATION_FAILED",
                    "Rendered file did not pass 30s H.264/AAC validation.",
                    http_status=422,
                )
            token = new_id("promo30").split("_", 1)[-1]
            output_path = output_dir / f"nova-customer-commercial-30s-{token}.mp4"
            copy_delivery(produced["commercial"], output_path)
            public_url = public_prefix + "/" + output_path.name
            click = interactive_commercial_pack(str(project.platform or "website"))
            products = list((produced.get("compose_summary") or {}).get("products_seen") or produced.get("products") or [])
            video_asset = self._save_text_asset(
                owner_id=owner_id,
                project_id=project_id,
                kind="video",
                title="30s AMICOR customer commercial",
                content=produced["script"],
                status="GENERATED",
                metadata={
                    "final_promo": True,
                    "render_mode": "existing_asset_commercial_30s",
                    "duration_seconds": produced["duration_seconds"],
                    "commercial_sha256": produced["sha256"],
                    "elapsed_seconds": produced["elapsed_seconds"],
                    "products_seen": products,
                    "narration_rate": produced["narration_rate"],
                    "script_source": script_selection.get("script_source"),
                    "click_destination": click,
                    "cta_url": "https://getamicor.com",
                    "lip_sync": True,
                    "body_lipsync": True,
                    "full_body_walking": True,
                    "existing_asset_footage": True,
                    "true_ai_motion_synthesis": False,
                    "preview_only": False,
                    "paid_provider_charges": False,
                    "quality_state": "EXISTING_ASSET_REVIEW",
                    "audio_present": produced["audio_present"],
                },
                url=public_url,
            )
            meta = dict(project.metadata or {})
            meta["narration_rate"] = speech_rate
            meta["interactive_commercial"] = click
            meta["commercial_asset_id"] = video_asset.id
            project.metadata = meta
            project.updated_at = _now()
            self.store.save_project(project)
            owner_preview = self.create_owner_preview_link(owner_id, project_id, video_asset.id)
            self._finish_job(
                job,
                status="GENERATED",
                message=(
                    f"30s existing-asset commercial ready in {produced['elapsed_seconds']}s. "
                    "Crystal walking footage, local lip sync, and authenticated download are available."
                ),
                asset_ids=[video_asset.id],
                provider="existing_asset_commercial",
            )
        except CreativeStudioError as exc:
            self._finish_job(job, status="ERROR", message=str(exc)[:500], asset_ids=[], provider="existing_asset_commercial")
            raise
        except Exception as exc:
            self._finish_job(job, status="ERROR", message=str(exc)[:500], asset_ids=[], provider="existing_asset_commercial")
            raise CreativeStudioError("EXISTING_ASSET_COMMERCIAL_FAILED", str(exc)[:500], http_status=422) from exc
        return {
            "job": job.as_dict(),
            "asset": video_asset.as_dict(),
            "url": public_url,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
            "owner_preview": owner_preview,
            "poll_url": f"/api/nova/creative/projects/{project_id}/jobs/{job.id}",
            "lip_sync": True,
            "full_body_walking": True,
            "genuine_motion_certified": False,
            "preview_only": False,
            "render_mode": "existing_asset_commercial_30s",
            "true_ai_motion_synthesis": False,
            "existing_asset_footage": True,
            "acceptance_gate_genuine_walking": "EXISTING_FOOTAGE",
            "paid_provider_charges": False,
            "mobile_download_ready": True,
            "publish_ready": False,
            "owner_review_required": True,
            "duration_target": 30,
            "script": produced["script"],
            "script_source": script_selection.get("script_source"),
            "narration_rate": produced["narration_rate"],
            "products_seen": products,
            "elapsed_seconds": produced["elapsed_seconds"],
            "cta_url": "https://getamicor.com",
            "validation": {
                "ok": bool(produced["audio_present"]) and 28.0 <= float(produced["duration_seconds"]) <= 32.0,
                "duration_seconds": produced["duration_seconds"],
            },
            "commercial_complete": False,
            "unsupported": {
                "commercial_60s": "held",
                "drama": "preview only",
                "cartoon": "not implemented",
                "film": "not implemented",
                "paid_generation": "off",
            },
        }

    def create_owner_preview_link(
        self, owner_id: str, project_id: str, asset_id: str, *, ttl_seconds: int = 3600
    ) -> dict[str, Any]:
        """Mint a secure, expiring owner-preview URL for one studio asset."""
        from app.core.nova.creative_studio.owner_preview import mint_owner_preview_token

        self._project_or_404(owner_id, project_id)
        asset = next((a for a in self.store.list_assets(project_id, owner_id) if a.id == asset_id), None)
        if asset is None:
            raise CreativeStudioError("ASSET_NOT_FOUND", "Asset not found.", http_status=404)
        path, _media_type, filename = self.open_asset_file(owner_id, project_id, asset_id)
        minted = mint_owner_preview_token(
            owner_id=owner_id,
            project_id=project_id,
            asset_id=asset_id,
            filename=filename or path.name,
            ttl_seconds=ttl_seconds,
        )
        return {
            **minted,
            "asset_id": asset_id,
            "project_id": project_id,
            "kind": asset.kind,
            "title": asset.title,
            "publish_ready": False,
            "external_publishing": False,
        }

    def _owned_contained_media(
        self,
        owner_id: str,
        project_id: str,
        asset_id: str,
        *,
        expect_suffixes: set[str],
        max_bytes: int,
    ) -> tuple[Any, Path]:
        """Resolve a project-owned asset inside the creative media root.

        Rejects missing files, traversal, symlink escapes, and oversized media.
        """
        from app.core.nova.creative_studio.providers import (
            _creative_media_root_and_prefix,
            _resolve_creative_media_url,
        )

        self._project_or_404(owner_id, project_id)
        asset = next((row for row in self.store.list_assets(project_id, owner_id) if row.id == asset_id), None)
        if asset is None:
            raise CreativeStudioError("NOT_FOUND", "Asset not found", http_status=404)
        raw_url = str(asset.url or "")
        if ".." in raw_url or (
            raw_url.startswith("/")
            and "/media/" not in raw_url
            and "/static/generated/" not in raw_url
        ):
            raise CreativeStudioError("MEDIA_PATH_REJECTED", "Asset media path is not a contained studio file.", http_status=422)
        resolved_url = _resolve_creative_media_url(asset.url)
        if resolved_url is None:
            raise CreativeStudioError("MEDIA_UNAVAILABLE", "This asset has no contained media file.", http_status=404)
        media_root, _prefix = _creative_media_root_and_prefix()
        cursor = resolved_url
        while cursor != media_root and cursor != cursor.parent:
            if cursor.is_symlink():
                raise CreativeStudioError("MEDIA_PATH_REJECTED", "Symlinked studio media is not accepted.", http_status=422)
            cursor = cursor.parent
        try:
            resolved = resolved_url.resolve(strict=True)
            root = media_root.resolve()
        except OSError as exc:
            raise CreativeStudioError("MEDIA_UNAVAILABLE", "This asset has no contained media file.", http_status=404) from exc
        if root not in resolved.parents and resolved != root:
            raise CreativeStudioError("MEDIA_PATH_REJECTED", "Asset media path is outside the studio store.", http_status=422)
        if not resolved.is_file() or resolved.suffix.lower() not in expect_suffixes:
            raise CreativeStudioError("MEDIA_UNAVAILABLE", "This asset is not the required contained media type.", http_status=422)
        if resolved.stat().st_size > max_bytes:
            raise CreativeStudioError("MEDIA_TOO_LARGE", "Asset exceeds the offline media size limit.", http_status=422)
        return asset, resolved

    def mix_project_soundtrack(
        self,
        owner_id: str,
        project_id: str,
        *,
        narration_asset_id: str,
        bed_asset_id: str | None = None,
        bed_source: str = "synthetic_test",
        bed_seconds: float | None = None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.models import new_id
        from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix
        from app.core.nova.creative_studio.soundtrack import (
            MAX_AUDIO_BYTES,
            SoundtrackError,
            mix_narration_with_ducked_bed,
        )

        _narration_asset, narration = self._owned_contained_media(
            owner_id,
            project_id,
            narration_asset_id,
            expect_suffixes={".wav", ".mp3", ".m4a"},
            max_bytes=MAX_AUDIO_BYTES,
        )
        bed_path = None
        if bed_asset_id:
            _bed_asset, bed_path = self._owned_contained_media(
                owner_id,
                project_id,
                bed_asset_id,
                expect_suffixes={".wav", ".mp3", ".m4a"},
                max_bytes=MAX_AUDIO_BYTES,
            )
        root, prefix = _creative_media_root_and_prefix()
        root.mkdir(parents=True, exist_ok=True)
        token = new_id("mix").split("_", 1)[-1]
        output = root / f"nova-soundtrack-{project_id[-8:]}-{token}.wav"
        try:
            mixed = mix_narration_with_ducked_bed(
                narration_wav=narration,
                output_wav=output,
                bed_wav=bed_path,
                bed_source=bed_source,
                bed_seconds=bed_seconds,
            )
        except SoundtrackError as exc:
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc
        mixed.pop("output_wav", None)
        mixed_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="audio",
            title="Soundtrack mix",
            content="Offline narration mix with ducked bed. Not original music. Not commercial approval.",
            status="GENERATED",
            metadata={
                "preview_only": True,
                "genuine_motion_certified": False,
                "commercial_approval": False,
                "narration_asset_id": narration_asset_id,
                "bed_asset_id": bed_asset_id,
                "paid_provider_charges": False,
            },
            url=f"{prefix}/{output.name}",
        )
        return {
            **mixed,
            "url": f"{prefix}/{output.name}",
            "asset_id": mixed_asset.id,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{mixed_asset.id}/file",
            "project_id": project_id,
            "narration_asset_id": narration_asset_id,
            "bed_asset_id": bed_asset_id,
        }

    def validate_project_export(
        self,
        owner_id: str,
        project_id: str,
        *,
        video_asset_id: str,
        duration_seconds: int,
        caption_asset_id: str | None = None,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.export_validation import MAX_VIDEO_BYTES, validate_duration_export

        asset, video = self._owned_contained_media(
            owner_id,
            project_id,
            video_asset_id,
            expect_suffixes={".mp4"},
            max_bytes=MAX_VIDEO_BYTES,
        )
        caption_path = None
        if caption_asset_id:
            _caption_asset, caption_path = self._owned_contained_media(
                owner_id,
                project_id,
                caption_asset_id,
                expect_suffixes={".srt", ".vtt", ".txt"},
                max_bytes=1_000_000,
            )
        else:
            sibling = video.with_suffix(".srt")
            if sibling.is_file() and not sibling.is_symlink():
                caption_path = sibling
        persisted = dict(asset.metadata or {})
        try:
            result = validate_duration_export(
                video,
                duration_seconds=duration_seconds,
                caption_path=caption_path,
                metadata=persisted,
            )
        except ValueError as exc:
            raise CreativeStudioError("EXPORT_REJECTED", str(exc), http_status=422) from exc
        result.pop("probe", None)
        return {
            **result,
            "project_id": project_id,
            "video_asset_id": video_asset_id,
            "publish_ready": False,
            "commercial_approval": False,
        }

    def complete_studio_test_checkout(self, owner_id: str, project_id: str, order_id: str) -> dict[str, Any]:
        from app.core.nova.creative_studio.studio_checkout import complete_test_checkout

        self._project_or_404(owner_id, project_id)
        try:
            order = complete_test_checkout(order_id, owner_id=owner_id, db=self._studio_db())
        except KeyError as exc:
            raise CreativeStudioError("NOT_FOUND", "Checkout order not found", http_status=404) from exc
        except ValueError as exc:
            raise CreativeStudioError("CHECKOUT_BLOCKED", str(exc), http_status=422) from exc
        if order.get("project_id") != project_id:
            raise CreativeStudioError("NOT_FOUND", "Checkout order not found", http_status=404)
        return {
            "order": order,
            "receipt": order.get("receipt"),
            "job_status": order.get("job_status"),
            "fulfillment": order.get("fulfillment"),
        }

    def studio_pricing(self) -> dict[str, Any]:
        from app.core.nova.creative_studio.studio_checkout import public_pricing

        return public_pricing()

    def start_studio_checkout(
        self,
        owner_id: str,
        project_id: str,
        *,
        customer_email: str | None = None,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.studio_checkout import create_studio_checkout_order

        quote = self.preflight_quote(owner_id, project_id)
        try:
            started = create_studio_checkout_order(
                owner_id=owner_id,
                project_id=project_id,
                customer_email=customer_email,
                success_url=success_url,
                cancel_url=cancel_url,
                estimated_render_cost_usd=float(quote.get("estimated_total_usd") or 0),
                db=self._studio_db(),
            )
        except ValueError as exc:
            raise CreativeStudioError("CHECKOUT_BLOCKED", str(exc), http_status=422) from exc
        except RuntimeError as exc:
            raise CreativeStudioError("CHECKOUT_UNAVAILABLE", str(exc), http_status=503) from exc
        order = started["order"]
        self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="export",
            title="AMICOR Studio checkout order",
            content=(
                f"Order {order['id']} · ${order['customer_price_usd']:.2f} · "
                f"{order['scope']} · status {order['status']}"
            ),
            status="GENERATED",
            metadata={
                "order": order,
                "checkout": started.get("checkout"),
                "quote_estimated_total_usd": quote.get("estimated_total_usd"),
            },
            url=None,
        )
        return {
            **started,
            "quote": {
                "estimated_total_usd": quote.get("estimated_total_usd"),
                "purchasing_enabled": False,
                "auto_top_up": False,
                "paid_render_allowed": quote.get("paid_render_allowed"),
            },
        }

    def list_studio_checkout_orders(self, owner_id: str, project_id: str) -> dict[str, Any]:
        from app.core.nova.creative_studio.studio_checkout import list_studio_orders

        self._project_or_404(owner_id, project_id)
        orders = list_studio_orders(owner_id=owner_id, project_id=project_id, db=self._studio_db())
        return {"project_id": project_id, "orders": orders, "pricing": self.studio_pricing()}

    def get_studio_checkout_order(self, owner_id: str, project_id: str, order_id: str) -> dict[str, Any]:
        from app.core.nova.creative_studio.studio_checkout import get_studio_order, sync_studio_order_from_stripe

        self._project_or_404(owner_id, project_id)
        db = self._studio_db()
        try:
            order = sync_studio_order_from_stripe(order_id, owner_id=owner_id, db=db)
        except KeyError as exc:
            raise CreativeStudioError("NOT_FOUND", "Checkout order not found", http_status=404) from exc
        except Exception:
            order = get_studio_order(order_id, owner_id=owner_id, db=db)
            if order is None:
                raise CreativeStudioError("NOT_FOUND", "Checkout order not found", http_status=404)
        if order.get("project_id") != project_id:
            raise CreativeStudioError("NOT_FOUND", "Checkout order not found", http_status=404)
        return {
            "order": order,
            "receipt": order.get("receipt"),
            "job_status": order.get("job_status"),
            "fulfillment": order.get("fulfillment"),
        }

    def render_offline_commercial(self, owner_id: str, project_id: str) -> dict[str, Any]:
        """30s-style montage from the saved storyboard. Does not call image, voice, or video providers."""
        from app.core.nova.creative_studio.click_destinations import replacement_pack
        from app.core.nova.creative_studio.offline_commercial import OfflineCommercialError, render_offline_montage

        project = self._project_or_404(owner_id, project_id)
        scenes = self.store.list_scenes(project_id, owner_id)
        if not scenes:
            raise CreativeStudioError("STORYBOARD_REQUIRED", "Generate the storyboard first.", http_status=422)
        vertical = str(project.platform or "").strip().lower() in {"tiktok", "instagram", "youtube shorts"}
        output_dir, public_prefix = _creative_media_root_and_prefix()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = new_id("promo").split("_", 1)[-1]
        output_path = output_dir / f"nova-offline-{token}.mp4"
        audio_path = output_dir / f"nova-offline-{token}.wav"
        job = self._start_job(owner_id, project_id, "offline_commercial")
        try:
            rendered = render_offline_montage(
                [scene.as_dict() for scene in scenes],
                output_mp4=output_path,
                audio_wav=audio_path,
                vertical=vertical,
            )
        except OfflineCommercialError as exc:
            self._finish_job(job, status="ERROR", message=exc.message, asset_ids=[], provider="nova_offline_montage")
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc
        except Exception as exc:
            self._finish_job(job, status="ERROR", message=str(exc), asset_ids=[], provider="nova_offline_montage")
            raise CreativeStudioError("OFFLINE_MONTAGE_FAILED", str(exc)[:500], http_status=422) from exc

        click = replacement_pack(project.platform)
        public_url = public_prefix + "/" + output_path.name
        audio_url = public_prefix + "/" + audio_path.name
        subtitle_url = public_prefix + "/" + output_path.with_suffix(".srt").name
        audio_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="audio",
            title="Offline narration",
            content="Local espeak narration of the reviewed storyboard. Not a paid presenter voice.",
            status="GENERATED",
            metadata={
                "provider_result": rendered["narration"],
                "paid_provider_charges": False,
                "lip_sync": False,
            },
            url=audio_url,
        )
        video_asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="video",
            title="Offline 30s AMICOR Nova montage",
            content=(
                "Local title-card montage with narration and burned captions. "
                "Not a lip-synced presenter. Not approved for public posting."
            ),
            status="GENERATED",
            metadata={
                "final_promo": True,
                **{key: value for key, value in rendered.items() if key != "subtitle_path"},
                "subtitle_url": subtitle_url,
                "click_destination": click,
                "external_publishing": False,
            },
            url=public_url,
        )
        self._finish_job(
            job,
            status="GENERATED",
            message=(
                f"Offline montage rendered at {rendered['duration_seconds']}s. "
                "No paid provider was called. Lip-sync and public posting stay off."
            ),
            asset_ids=[video_asset.id, audio_asset.id],
            provider="nova_offline_montage",
        )
        narration = rendered.get("narration") or {}
        return {
            "job": job.as_dict(),
            "asset": video_asset.as_dict(),
            "audio": audio_asset.as_dict(),
            "url": public_url,
            "download_url": f"/api/nova/creative/projects/{project_id}/assets/{video_asset.id}/file",
            "audio_download_url": f"/api/nova/creative/projects/{project_id}/assets/{audio_asset.id}/file",
            "poll_url": f"/api/nova/creative/projects/{project_id}/jobs/{job.id}",
            "click_destination": click,
            "lip_sync": False,
            "render_mode": "offline_montage_not_lipsync",
            "pipeline": rendered["pipeline"],
            "commercial_complete": False,
            "license_status": narration.get("license_status") or "AMBER",
            "commercial_use": narration.get("commercial_use") or "",
            "paid_provider_charges": False,
            "paid_render_allowed": False,
            "readiness_note": "License stays AMBER until the owner accepts the local narration license. Publishing is held.",
        }

    def get_generation_job(self, owner_id: str, project_id: str, job_id: str) -> dict[str, Any]:
        """Read one saved job. Polling this route does not start a provider."""
        self._project_or_404(owner_id, project_id)
        job = next((row for row in self.store.list_jobs(project_id, owner_id) if row.id == job_id), None)
        if job is None:
            raise CreativeStudioError("NOT_FOUND", "Job not found", http_status=404)
        lip_sync = False
        paid = False
        assets = {row.id: row for row in self.store.list_assets(project_id, owner_id)}
        for asset_id in job.result_asset_ids or []:
            asset = assets.get(asset_id)
            meta = dict((asset.metadata if asset is not None else None) or {})
            from app.core.nova.creative_studio.export import genuine_motion_certified

            if genuine_motion_certified(meta) and meta.get("lip_sync") is True:
                lip_sync = True
        if job.provider in {
            "nova_offline_montage",
            "nova_walking_presenter",
            "nova_walking_commercial",
            "nova_ffmpeg_fallback",
            "local_studio_commercial",
        }:
            lip_sync = False
            paid = False
        download_url = None
        asset_payload = None
        for asset_id in job.result_asset_ids or []:
            asset = assets.get(asset_id)
            if asset is not None and asset.kind == "video" and asset.url:
                asset_payload = asset.as_dict()
                download_url = f"/api/nova/creative/projects/{project_id}/assets/{asset.id}/file"
                break
        return {
            "job": job.as_dict(),
            "ready": job.status in {"GENERATED", "ERROR"},
            "lip_sync": lip_sync,
            "paid_provider_charges": paid,
            "preview_only": not lip_sync,
            "genuine_motion_certified": bool(lip_sync),
            "asset": asset_payload,
            "download_url": download_url,
            "url": None if asset_payload is None else asset_payload.get("url"),
        }

    def open_asset_file(
        self,
        owner_id: str,
        project_id: str,
        asset_id: str,
        *,
        part: str | None = None,
    ) -> tuple[Path, str, str]:
        """Owner-scoped file for playback download. Another account gets not found."""
        from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix, _resolve_creative_media_url

        wanted = str(part or "media").strip().lower()
        is_captions = wanted in {"captions", "caption", "srt", "subtitles"}
        if wanted != "media" and not is_captions:
            raise CreativeStudioError("INVALID_INPUT", "Unknown download part.", http_status=400)
        self._project_or_404(owner_id, project_id)
        asset = next((row for row in self.store.list_assets(project_id, owner_id) if row.id == asset_id), None)
        if asset is None:
            raise CreativeStudioError("NOT_FOUND", "Asset not found", http_status=404)
        base_path = _resolve_creative_media_url(asset.url)
        if is_captions:
            meta = asset.metadata or {}
            caption_url = meta.get("subtitle_url") or meta.get("captions_url")
            path = _resolve_creative_media_url(caption_url) if caption_url else None
            if path is None and base_path is not None:
                path = base_path.with_suffix(".srt")
            if path is None or not path.is_file():
                raise CreativeStudioError(
                    "CAPTIONS_UNAVAILABLE",
                    "This asset has no downloadable captions sidecar.",
                    http_status=404,
                )
        else:
            path = base_path
            if path is None or not path.is_file():
                raise CreativeStudioError("MEDIA_UNAVAILABLE", "This asset has no downloadable file.", http_status=404)
        root, _prefix = _creative_media_root_and_prefix()
        cursor = path
        while cursor != root and cursor != cursor.parent:
            if cursor.is_symlink():
                raise CreativeStudioError("MEDIA_PATH_REJECTED", "Symlinked studio media is not accepted.", http_status=422)
            cursor = cursor.parent
        try:
            resolved = path.resolve(strict=True)
            root_resolved = root.resolve()
        except OSError as exc:
            raise CreativeStudioError("MEDIA_UNAVAILABLE", "This asset has no downloadable file.", http_status=404) from exc
        if resolved != root_resolved and root_resolved not in resolved.parents:
            raise CreativeStudioError("MEDIA_UNAVAILABLE", "Asset file is outside the studio media directory.", http_status=404)
        media_types = {
            ".mp4": "video/mp4",
            ".webm": "video/webm",
            ".wav": "audio/wav",
            ".mp3": "audio/mpeg",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".srt": "application/x-subrip",
        }
        media_type = media_types.get(resolved.suffix.lower(), "application/octet-stream")
        filename = _download_filename(asset.title, resolved.suffix.lower(), captions=is_captions)
        return resolved, media_type, filename

    def visual_production_status(self) -> dict[str, Any]:
        from app.core.nova.creative_studio.visual_production import (
            acceptance_commands,
            generation_blockers,
            visual_provider_inventory,
        )

        inventory = visual_provider_inventory()
        return {
            "product_id": "creative_studio",
            "sandbox": True,
            "preview_only_default": True,
            "inventory": inventory,
            "blockers": generation_blockers(inventory=inventory),
            "acceptance_commands": acceptance_commands(),
            "genuine_stills_available_without_spend": False,
            "genuine_motion_available_without_spend": False,
            "purchases_credits": False,
            "publish_ready": False,
        }

    def save_character_reference(
        self,
        owner_id: str,
        project_id: str,
        *,
        name: str,
        description: str,
        voice: str = "",
        visual_style: str = "photorealistic",
    ) -> dict[str, Any]:
        from app.core.nova.creative_studio.visual_production import character_reference

        self._project_or_404(owner_id, project_id)
        try:
            reference = character_reference(
                name=name,
                description=description,
                voice=voice,
                visual_style=visual_style,
            )
        except ValueError as exc:
            raise CreativeStudioError("INVALID_INPUT", str(exc), http_status=422) from exc
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="character_reference",
            title=f"Character reference · {reference['name']}",
            content=json.dumps(reference, sort_keys=True),
            status="GENERATED",
            metadata=reference,
            url=None,
        )
        return {"asset": asset.as_dict(), "character": reference, "preview_only": True}

    def run_visual_production(
        self,
        owner_id: str,
        project_id: str,
        *,
        visual_style: str = "photorealistic",
        character_name: str,
        character_description: str,
        character_voice: str = "",
        duration_seconds: int = 15,
        assemble_preview: bool = True,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Unified customer workflow. Paid stills/motion stay blocked without owner spend."""
        from app.core.nova.creative_studio.flags import image_provider_live_enabled, video_provider_live_enabled
        from app.core.nova.creative_studio.visual_production import (
            acceptance_commands,
            generation_blockers,
            normalize_visual_style,
            visual_provider_inventory,
        )

        project = self._project_or_404(owner_id, project_id)
        try:
            style = normalize_visual_style(visual_style)
            seconds = int(duration_seconds)
        except (TypeError, ValueError) as exc:
            raise CreativeStudioError("INVALID_INPUT", str(exc), http_status=422) from exc
        if seconds not in {15, 30, 60}:
            raise CreativeStudioError("DURATION_INVALID", "Duration must be 15, 30, or 60.", http_status=422)

        inventory = visual_provider_inventory()
        blockers = generation_blockers(inventory=inventory)
        saved = self.save_character_reference(
            owner_id,
            project_id,
            name=character_name,
            description=character_description,
            voice=character_voice,
            visual_style=style,
        )
        character = saved["character"]
        steps: dict[str, Any] = {
            "character_reference": saved,
        }

        if project.project_type == "short_drama":
            steps["storyboard"] = {
                "status": "USE_DRAMA_PLANNER",
                "message": "Two-character projects use the Short drama planner. Photoreal dual animation remains preview-only.",
                "preview_only": True,
            }
        else:
            steps["script"] = self.generate_script(owner_id, project_id)
            steps["caption"] = self.generate_caption(owner_id, project_id)
            steps["storyboard"] = self.generate_storyboard(
                owner_id,
                project_id,
                visual_style=style,
                character=character,
            )
            steps["image_prompt"] = self.generate_image_prompt(
                owner_id,
                project_id,
                aspect_ratio="9:16",
                visual_style=style,
                character=character,
            )

        try:
            if image_provider_live_enabled():
                self.require_budget_confirmation_for_paid(owner_id, project_id)
            image_result = self.request_image_generation(
                owner_id,
                project_id,
                aspect_ratio="9:16",
                visual_style=style,
                character=character,
            )
        except CreativeStudioError as exc:
            image_result = {
                "asset_generated": False,
                "genuine_generation": False,
                "status": exc.code,
                "message": exc.message,
            }
        steps["image"] = image_result
        steps["motion"] = {
            "attempted": False,
            "genuine_motion_certified": False,
            "preview_only": True,
            "status": "BLOCKED",
            "message": (
                "Image-to-video and two-character animation were not invoked. "
                "Genuine motion requires owner-authorized live flags, a dollar ceiling, and verified credits."
            ),
            "live_enabled": video_provider_live_enabled(),
        }

        preview = None
        soundtrack = None
        export_check = None
        if assemble_preview and project.project_type != "short_drama":
            preview = self.render_walking_commercial(
                owner_id,
                project_id,
                duration_seconds=seconds,
                organization_id=organization_id,
            )
            steps["preview_assemble"] = {
                "asset_id": (preview.get("asset") or {}).get("id"),
                "preview_only": True,
                "genuine_motion_certified": False,
                "lip_sync": False,
                "download_url": preview.get("download_url"),
            }
            narration = next(
                (
                    row
                    for row in self.store.list_assets(project_id, owner_id)
                    if row.kind == "audio" and row.url
                ),
                None,
            )
            if narration is not None:
                soundtrack = self.mix_project_soundtrack(
                    owner_id,
                    project_id,
                    narration_asset_id=narration.id,
                    bed_source="synthetic_test",
                    bed_seconds=float(min(seconds, 15)),
                )
                steps["soundtrack"] = {
                    "asset_id": soundtrack.get("asset_id"),
                    "download_url": soundtrack.get("download_url"),
                    "preview_only": True,
                    "commercial_approval": False,
                }
            video_asset = preview.get("asset") or {}
            if video_asset.get("id"):
                export_check = self.validate_project_export(
                    owner_id,
                    project_id,
                    video_asset_id=video_asset["id"],
                    duration_seconds=seconds,
                )
                steps["export_validation"] = export_check

        delivery = None
        if preview and (preview.get("asset") or {}).get("id"):
            asset_id = preview["asset"]["id"]
            delivery = {
                "asset_id": asset_id,
                "download_url": f"/api/nova/creative/projects/{project_id}/assets/{asset_id}/file",
                "captions_download_url": f"/api/nova/creative/projects/{project_id}/assets/{asset_id}/file?part=captions",
                "authenticated": True,
                "publish_ready": False,
            }

        return {
            "project_id": project_id,
            "visual_style": style,
            "character": character,
            "duration_seconds": seconds,
            "steps": steps,
            "blockers": blockers,
            "inventory": {
                "openai_key_present": inventory.get("openai_key_present"),
                "fal_key_present": inventory.get("fal_key_present"),
                "image_live_enabled": (inventory.get("image") or {}).get("live_enabled"),
                "video_live_enabled": (inventory.get("video") or {}).get("live_enabled"),
            },
            "delivery": delivery,
            "acceptance_commands": acceptance_commands(project_id=project_id),
            "preview_only": True,
            "still_preview": True,
            "genuine_generation": False,
            "genuine_motion_certified": False,
            "commercial_approval": False,
            "publish_ready": False,
            "paid_provider_charges": False,
            "purchases_credits": False,
        }

    def export_project(self, owner_id: str, project_id: str, *, fmt: str = "json") -> dict[str, Any]:
        detail = self.get_project(owner_id, project_id)
        job = self._start_job(owner_id, project_id, "export")
        exported = export_project_package(detail, fmt=fmt)
        asset = self._save_text_asset(
            owner_id=owner_id,
            project_id=project_id,
            kind="export",
            title=f"Export ({exported['format']})",
            content=exported["content"],
            status="GENERATED",
            metadata={"mime_type": exported["mime_type"]},
            url=None,
        )
        self._finish_job(job, status="GENERATED", message="Export package ready for download.", asset_ids=[asset.id])
        return {"job": job.as_dict(), "export": exported, "asset": asset.as_dict()}


def _download_filename(title: str, suffix: str, *, captions: bool = False) -> str:
    cleaned = []
    for char in str(title or ""):
        cleaned.append(char if char.isalnum() or char in {"-", "_"} else "-")
    stem = "".join(cleaned).strip("-")[:80] or "nova-asset"
    if captions:
        return stem + "-captions.srt"
    return stem + (suffix if suffix.startswith(".") else "")


def get_service(db=None) -> CreativeStudioService:
    """Return Creative Studio service.

    Production/router path should pass a SQLAlchemy Session so records persist.
    Unit tests may inject an in-memory CreativeStudioStore directly.
    """
    if db is not None:
        return CreativeStudioService(get_db_store(db))
    return CreativeStudioService()
