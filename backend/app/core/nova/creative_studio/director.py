"""AMICOR AI Creative Director V2 — beginner-first orchestration.

Deterministic guided templates, not live model intelligence. Default OFF.
Reuses existing Creative Studio services. Isolated synthetic storage only.
"""

from __future__ import annotations

import json
import os
import threading
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.nova.creative_studio.director_intents import apply_plain_language, assistant_reply, is_injection
from app.core.nova.creative_studio.director_isolated import (
    isolated_media_root,
    isolated_review_configured,
    isolated_session_root,
    refuse_protected_reference_before_lookup,
)
from app.core.nova.creative_studio.director_protect import (
    ProtectedProjectError,
    assert_fixture_is_original,
    assert_not_protected,
)
from app.core.nova.creative_studio.director_rehearsal import (
    RehearsalError,
    create_rehearsal_copy,
    rollback_rehearsal_copy,
)
from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE, director_v2_enabled
from app.core.nova.creative_studio.generation import generate_content_pack
from app.core.nova.creative_studio.models import new_id
from app.core.nova.creative_studio.safety import BLOCK, screen_creative_text
from app.core.nova.creative_studio.service import CreativeStudioError

DIRECTOR_MODES = ("guided", "automatic", "professional")
DEFAULT_MODE = "guided"

DIRECTOR_STAGES = (
    "idea",
    "intake",
    "plan",
    "script_storyboard",
    "assets_rights",
    "cast_voice_rigging",
    "scene_timeline",
    "preflight",
    "approved_render",
    "rendering",
    "review_revise",
    "export_ready",
    "delivered",
)

STAGE_LABELS = {
    "idea": "Describe the project",
    "intake": "Choose the format",
    "plan": "Review the production plan",
    "script_storyboard": "Script and storyboard",
    "assets_rights": "Assets and rights",
    "cast_voice_rigging": "Cast, voice, and rigging",
    "scene_timeline": "Scenes and timeline",
    "preflight": "Check missing items",
    "approved_render": "Approve a local preview",
    "rendering": "Assemble the preview",
    "review_revise": "Review and revise",
    "export_ready": "Export is ready",
    "delivered": "Private delivery",
}

STAGE_STATUS = (
    "completed",
    "in_progress",
    "needs_customer_input",
    "not_started",
    "approval_required",
    "unavailable",
    "failed",
    "blocked",
    "paused",
    "cancelled",
)

DIRECTOR_CATEGORIES: dict[str, dict[str, Any]] = {
    "movie": {
        "id": "movie",
        "label": "Movie (including long-form)",
        "acceptance_id": "A06",
        "studio_project_type": "animated_movie",
        "studio_workspace": "movie",
        "platform": "YouTube",
        "aspect": "16:9",
        "duration_seconds": 1800,
        "existing_tools": ["movie-studio", "talking-cartoon", "animated-movie"],
    },
    "business_commercial": {
        "id": "business_commercial",
        "label": "Business commercial",
        "acceptance_id": "A02",
        "studio_project_type": "promo_video",
        "studio_workspace": "commercial",
        "platform": "YouTube",
        "aspect": "16:9",
        "duration_seconds": 30,
        "existing_tools": ["walking-commercial", "offline-commercial", "presenter"],
    },
    "music_video": {
        "id": "music_video",
        "label": "Music video",
        "acceptance_id": "A04",
        "studio_project_type": "music_video",
        "studio_workspace": "music",
        "platform": "YouTube",
        "aspect": "16:9",
        "duration_seconds": 210,
        "existing_tools": ["music-video", "original-soundtrack"],
    },
    "original_soundtrack": {
        "id": "original_soundtrack",
        "label": "Original soundtrack",
        "acceptance_id": "A05",
        "studio_project_type": "music_video",
        "studio_workspace": "music",
        "platform": "generic",
        "aspect": "audio",
        "duration_seconds": 150,
        "existing_tools": ["original-soundtrack", "soundtrack-mix"],
    },
    "social_media_video": {
        "id": "social_media_video",
        "label": "Social media video",
        "acceptance_id": "A01",
        "studio_project_type": "social_post",
        "studio_workspace": "commercial",
        "platform": "TikTok",
        "aspect": "9:16",
        "duration_seconds": 45,
        "existing_tools": ["caption", "export", "short-video"],
    },
    "childrens_story": {
        "id": "childrens_story",
        "label": "Children's story",
        "acceptance_id": "A03",
        "studio_project_type": "animated_movie",
        "studio_workspace": "movie",
        "platform": "YouTube",
        "aspect": "16:9",
        "duration_seconds": 180,
        "existing_tools": ["movie-studio", "storyboard"],
    },
    "educational_cartoon": {
        "id": "educational_cartoon",
        "label": "Educational cartoon",
        "acceptance_id": "B01",
        "studio_project_type": "animated_movie",
        "studio_workspace": "movie",
        "platform": "YouTube",
        "aspect": "16:9",
        "duration_seconds": 90,
        "existing_tools": ["movie-studio", "talking-cartoon", "storyboard"],
    },
    "business_production_package": {
        "id": "business_production_package",
        "label": "Business production package",
        "acceptance_id": "A07",
        "studio_project_type": "promo_video",
        "studio_workspace": "production",
        "platform": "LinkedIn",
        "aspect": "mixed",
        "duration_seconds": 30,
        "existing_tools": ["export", "brand", "walking-commercial"],
    },
    "image_production": {
        "id": "image_production",
        "label": "Image production",
        "acceptance_id": "A08",
        "studio_project_type": "social_image",
        "studio_workspace": "image",
        "platform": "Instagram",
        "aspect": "1:1",
        "duration_seconds": None,
        "existing_tools": ["image-prompt", "image"],
    },
}

# Longest local preview allowed per category (defaults in DIRECTOR_CATEGORIES may be shorter).
PLAN_DURATION_CAPS = {
    "movie": 1800,
    "business_commercial": 60,
    "music_video": 210,
    "original_soundtrack": 150,
    "social_media_video": 60,
    "childrens_story": 180,
    "educational_cartoon": 90,
    "business_production_package": 60,
}

CATEGORY_ALIASES = {
    "educational-cartoon": "educational_cartoon",
    "educational_cartoon": "educational_cartoon",
}


def resolve_director_category(category: str | None) -> str | None:
    """Map a caller category or alias onto a registered Director type."""
    raw = str(category or "").strip()
    if not raw:
        return None
    if raw in DIRECTOR_CATEGORIES:
        return raw
    alias = CATEGORY_ALIASES.get(raw)
    if alias in DIRECTOR_CATEGORIES:
        return alias
    return None


def plan_duration_cap(category: str) -> int:
    if category in PLAN_DURATION_CAPS:
        return int(PLAN_DURATION_CAPS[category])
    default = DIRECTOR_CATEGORIES.get(category, {}).get("duration_seconds")
    if default:
        return int(default)
    return 180

ACTION_REGISTRY = {
    "create_project": {
        "reversible": True,
        "requires_approval": False,
        "description": "Create a private Creative Studio project from the approved plan.",
    },
    "set_mode": {
        "reversible": True,
        "requires_approval": False,
        "description": "Switch Guided, Automatic, or Professional guidance. Authorization does not change.",
    },
    "update_plan": {
        "reversible": True,
        "requires_approval": False,
        "description": "Update the structured production plan.",
    },
    "generate_script": {
        "reversible": True,
        "requires_approval": False,
        "description": "Generate an original planning script using existing Studio templates.",
    },
    "generate_storyboard": {
        "reversible": True,
        "requires_approval": False,
        "description": "Generate an original storyboard using existing Studio templates.",
    },
    "acknowledge_rights": {
        "reversible": True,
        "requires_approval": True,
        "description": "Record export rights and consent for original or licensed fixtures.",
    },
    "validate_missing": {
        "reversible": True,
        "requires_approval": False,
        "description": "List missing items and why the next step needs them.",
    },
    "propose_soundtrack": {
        "reversible": True,
        "requires_approval": False,
        "description": "Propose an original local soundtrack. No paid music provider.",
    },
    "revise_scene": {
        "reversible": True,
        "requires_approval": True,
        "description": "Revise one scene, show a diff, and keep unrelated scenes.",
    },
    "assign_media": {
        "reversible": True,
        "requires_approval": False,
        "description": "Import original stills, footage, or authorized audio into this private Director project.",
    },
    "start_local_preview": {
        "reversible": False,
        "requires_approval": True,
        "description": "Start an approved local illustrated preview. Never paid generation.",
    },
    "poll_status": {
        "reversible": True,
        "requires_approval": False,
        "description": "Read job and stage status.",
    },
    "export_deliverable": {
        "reversible": False,
        "requires_approval": True,
        "description": "Prepare a private download. No publishing.",
    },
    "cancel": {
        "reversible": True,
        "requires_approval": False,
        "description": "Cancel in-progress Director work without deleting accepted files.",
    },
    "pause": {
        "reversible": True,
        "requires_approval": False,
        "description": "Pause and keep resume state.",
    },
    "back": {
        "reversible": True,
        "requires_approval": False,
        "description": "Return to the previous stage without deleting accepted files.",
    },
    "retry": {
        "reversible": True,
        "requires_approval": False,
        "description": "Retry the last safe Director step.",
    },
    "capture_intent": {
        "reversible": True,
        "requires_approval": False,
        "description": "Store creative intent on the editable plan. Live AI planning stays blocked.",
    },
    "rehearsal_copy": {
        "reversible": True,
        "requires_approval": False,
        "description": "Owner-only isolated JSON rehearsal copy of a fictional mock. Never copies family media.",
    },
    "rehearsal_rollback": {
        "reversible": True,
        "requires_approval": False,
        "description": "Delete a rehearsal copy folder. Source session IDs and files stay.",
    },
}

CUSTOMER_NEXT_ACTION = {
    "choose_category": "Choose what you want to make.",
    "update_plan": "Review or update the production plan.",
    "create_project": "Create a private Studio project from this plan.",
    "generate_script": "Create the original script.",
    "generate_storyboard": "Create the original storyboard.",
    "acknowledge_rights": "Confirm original or licensed fixtures, then continue.",
    "validate_missing": "Add the missing items listed, then continue.",
    "propose_soundtrack": "Propose an original local soundtrack.",
    "revise_scene": "Edit one scene. Unrelated scenes stay as they are.",
    "assign_media": "Import an original product still, presenter, footage, or authorized audio. Draft preview stays a labeled placeholder if you skip this.",
    "start_local_preview": "Approve, then start a local illustrated preview. Paid generation stays off.",
    "poll_status": "Wait for the local preview to finish, or refresh this page.",
    "export_deliverable": "Prepare a private download. Nothing is published. For a movie, type production then continue only if you want the reviewed full-length export; the 30-second preview stays separate.",
    "download": "Download your private file. It is not published.",
    "resume_or_export": "Continue this project or export a private file.",
    "resume": "Continue this saved project.",
    "cancel": "Cancel in-progress work. Accepted files are kept.",
    "pause": "Pause and keep this project for later.",
    "set_mode": "Stay in Guided, Automatic, or Professional. Permissions do not change.",
    "back": "Return to the previous stage. Accepted files are kept.",
    "retry": "Retry the last safe step.",
    "capture_intent": "Describe the story you want. Live AI planning stays blocked.",
    "rehearsal_copy": "Create an isolated fictional rehearsal copy. Family projects stay frozen.",
    "rehearsal_rollback": "Remove a rehearsal copy. Originals stay.",
}

STAGE_NEXT_ACTION = {
    "idea": "choose_category",
    "intake": "update_plan",
    "plan": "create_project",
    "script_storyboard": "generate_script",
    "assets_rights": "acknowledge_rights",
    "cast_voice_rigging": "validate_missing",
    "scene_timeline": "validate_missing",
    "preflight": "validate_missing",
    "approved_render": "start_local_preview",
    "rendering": "poll_status",
    "review_revise": "revise_scene",
    "export_ready": "export_deliverable",
    "delivered": "download",
}

RENDER_EXPORT_ACTIONS = frozenset({"start_local_preview", "export_deliverable"})
PAID_OR_EXTERNAL_ACTIONS = frozenset(
    {
        "enable_paid_generation",
        "publish",
        "checkout",
        "outreach",
        "purchase_credits",
        "rotate_credentials",
        "deploy",
        "merge",
    }
)

_STORE_LOCK = threading.Lock()
_SESSION_LOCKS_GUARD = threading.Lock()
_SESSION_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_CANCEL_FLAGS_GUARD = threading.Lock()
_CANCEL_FLAGS: dict[tuple[str, str], threading.Event] = {}


def _session_lock(owner_id: str, session_id: str) -> threading.Lock:
    key = (str(owner_id), str(session_id))
    with _SESSION_LOCKS_GUARD:
        lock = _SESSION_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _SESSION_LOCKS[key] = lock
        return lock


def _cancel_flag(owner_id: str, session_id: str) -> threading.Event:
    key = (str(owner_id), str(session_id))
    with _CANCEL_FLAGS_GUARD:
        flag = _CANCEL_FLAGS.get(key)
        if flag is None:
            flag = threading.Event()
            _CANCEL_FLAGS[key] = flag
        return flag


def _cancel_blocks_new_encode(session: dict[str, Any], owner_id: str, session_id: str) -> bool:
    """Refuse a new encode when cancel is live. Clear leftover flags from a finished cancel."""
    status = str(session.get("status") or "")
    if status in {"cancelled", "paused"}:
        return True
    flag = _cancel_flag(owner_id, session_id)
    if not flag.is_set():
        return False
    if status == "in_progress" or str(session.get("stage") or "") == "rendering":
        return True
    flag.clear()
    return False


def _file_artifact_basename(row: dict[str, Any]) -> str:
    return Path(str(row.get("path") or row.get("name") or row.get("filename") or "")).name


def _merge_file_artifacts(session: dict[str, Any], incoming: list[dict[str, Any]] | None) -> None:
    """Keep the latest file for each basename so re-preview downloads the new cut."""
    rows = [row for row in incoming or [] if row]
    if not rows:
        return
    names = {_file_artifact_basename(row) for row in rows}
    names.discard("")
    kept: list[dict[str, Any]] = []
    for row in session.get("artifacts") or []:
        name = _file_artifact_basename(row)
        if name and name in names and (row.get("path") or row.get("filename")):
            continue
        kept.append(row)
    kept.extend(rows)
    session["artifacts"] = kept


class DirectorError(Exception):
    def __init__(self, code: str, message: str, *, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def isolated_root() -> Path:
    return isolated_session_root()


def _session_path(owner_id: str, session_id: str) -> Path:
    safe_owner = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in owner_id)[:80]
    return isolated_root() / safe_owner / f"{session_id}.json"


def _audit_path(owner_id: str) -> Path:
    safe_owner = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in owner_id)[:80]
    return isolated_root() / safe_owner / "audit.jsonl"


def public_categories() -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"],
            "label": row["label"],
            "acceptance_id": row["acceptance_id"],
            "workspace": row["studio_workspace"],
            "aspect": row["aspect"],
            "duration_seconds": row["duration_seconds"],
            "existing_tools": list(row["existing_tools"]),
        }
        for row in DIRECTOR_CATEGORIES.values()
    ]


def public_status() -> dict[str, Any]:
    enabled = director_v2_enabled()
    return {
        "enabled": enabled,
        "default_enabled": False,
        "default_mode": DEFAULT_MODE,
        "modes": list(DIRECTOR_MODES),
        "stages": list(DIRECTOR_STAGES),
        "stage_labels": dict(STAGE_LABELS),
        "categories": public_categories(),
        "intelligence": "deterministic_templates",
        "live_model": False,
        "live_ai": "BLOCKED",
        "live_ai_prerequisite": (
            "A verified zero-incremental-cost local inference runtime (for example an already-installed "
            "included ollama model with no billed tokens) must be present. Paid providers including FAL "
            "and OpenAI remain unused."
        ),
        "singing": "BLOCKED",
        "true_lip_sync": "BLOCKED",
        "phoneme_alignment": "owner_word_timing_import_only",
        "capabilities": {
            "live_ai": "BLOCKED",
            "singing": "BLOCKED",
            "true_lip_sync": "BLOCKED",
            "phoneme_alignment": "owner_word_timing_import_only",
            "vocal_stem_import": True,
            "word_timing_import": True,
            "guided_workflow": True,
            "deterministic_templates": True,
        },
        "motion": "illustrated_puppet_keyframes",
        "release_stop_active": RELEASE_STOP_ACTIVE,
        "sales_enabled": False,
        "paid_generation": False,
        "external_publishing": False,
        "protected_project_guard": True,
        "isolated_review_required": True,
        "isolated_review_configured": isolated_review_configured(),
        "shared_studio_db": False,
        "beginner_default": "guided",
        "message": (
            "AMICOR AI Creative Director is included in Studio when enabled for private review. "
            "Guidance uses built-in templates. Live AI is BLOCKED until a verified zero-cost local model is present."
            if enabled
            else "Creative Director V2 is installed but disabled. Existing Studio behavior is unchanged."
        ),
    }


def _empty_plan(category_id: str, prompt: str) -> dict[str, Any]:
    spec = DIRECTOR_CATEGORIES[category_id]
    duration = spec["duration_seconds"]
    scene_count = 6 if category_id in {"movie", "childrens_story", "educational_cartoon", "music_video"} else (3 if duration else 1)
    scene_seconds = None
    if duration and scene_count:
        scene_seconds = round(float(duration) / scene_count, 3)
    scenes = []
    for index in range(scene_count):
        scenes.append(
            {
                "index": index + 1,
                "heading": f"Scene {index + 1}",
                "description": f"Original planned beat {index + 1} for {spec['label']}.",
                "duration_seconds": scene_seconds,
                "roles": [],
                "camera": ("wide", "medium", "close", "reaction")[index % 4] if spec["aspect"] != "audio" else None,
                "dialogue": "",
                "captions": True,
                "story_beat": ("goal", "conflict", "discovery", "resolution")[index % 4],
                "action": "talk" if index % 2 == 0 else "react",
            }
        )
    return {
        "version": 1,
        "category": category_id,
        "title": "",
        "prompt": prompt,
        "duration_seconds": duration,
        "aspect_ratio": spec["aspect"],
        "style": "original illustrated",
        "audience": "",
        "scenes": scenes,
        "characters": [],
        "brand_assets": [],
        "camera_motion": "illustrated pan/hold" if spec["aspect"] != "audio" else None,
        "dialogue_recordings": [],
        "captions": True,
        "audio": {"soundtrack": "original_local", "sfx": []},
        "output_formats": ["mp4"] if spec["aspect"] != "audio" else ["wav"],
        "review_milestones": list(DIRECTOR_STAGES),
        "rights": {"original_or_cleared": False, "consent_acknowledged": False},
        "cast_limit_note": "Movie Studio imported casts follow verified engine memory limits; extras are shown, not silently dropped.",
        "engine_character_ceiling": 2000,
    }


def _stage_board(current: str, *, blocked: str | None = None, failed: str | None = None) -> list[dict[str, Any]]:
    current_index = DIRECTOR_STAGES.index(current) if current in DIRECTOR_STAGES else 0
    rows = []
    for index, stage in enumerate(DIRECTOR_STAGES):
        if blocked == stage:
            status = "blocked"
        elif failed == stage:
            status = "failed"
        elif index < current_index:
            status = "completed"
        elif index == current_index:
            status = "in_progress"
        else:
            status = "needs_customer_input" if stage in {"intake", "plan", "assets_rights", "approved_render"} else "not_started"
        rows.append(
            {
                "id": stage,
                "label": STAGE_LABELS[stage],
                "status": status,
            }
        )
    return rows


def _guidance(session: dict[str, Any]) -> dict[str, Any]:
    stage = session["stage"]
    mode = session["mode"]
    category = session.get("category")
    missing = list(session.get("missing") or [])
    next_action = session.get("next_action") or "choose_category"
    why = {
        "idea": "A short description lets the Director pick the right Studio tools.",
        "intake": "Choosing a production type sets duration, aspect ratio, and workspace.",
        "plan": "The plan is a review copy you can edit before any files are made.",
        "script_storyboard": "An original script and storyboard keep later scenes consistent.",
        "assets_rights": "Only original or rights-cleared fixtures may be used.",
        "cast_voice_rigging": "Roles stay on this tenant's project so they restore after refresh.",
        "scene_timeline": "Timing tells the local encoder how long each beat should last.",
        "preflight": "Preflight lists missing items instead of failing with a technical error.",
        "approved_render": "Local preview and export need an explicit approval. Paid generation stays off.",
        "rendering": "The encoder reports progress from real files, not placeholders.",
        "review_revise": "You can change one scene without rebuilding unrelated work.",
        "export_ready": "Download stays private. Nothing is published.",
        "delivered": "The private deliverable is stored on this isolated tenant project.",
    }
    expected = {
        "movie": "A landscape MP4 assembled from original illustrated chapters.",
        "business_commercial": "15, 30, and 60 second MP4 variants for a fictional brand.",
        "music_video": "An original soundtrack timed to illustrated picture cuts.",
        "original_soundtrack": "A playable original WAV assigned to this project.",
        "social_media_video": "A 30–60 second vertical MP4 with captions and a fictional CTA.",
        "childrens_story": "A 2–5 minute landscape story MP4 with original characters.",
        "educational_cartoon": "A 90-second six-character educational cartoon MP4 with original spoken lines.",
        "business_production_package": "A private ZIP with commercial, social, images, and a brand brief.",
        "image_production": "Original PNG/JPEG character, background, and marketing images.",
    }.get(category or "", "A private Studio project you can resume.")
    unsupported = []
    if RELEASE_STOP_ACTIVE:
        unsupported.append("Movie Studio produce remains HTTP 409 RELEASE_STOP.")
    unsupported.append("Live paid image, voice, and photoreal motion providers stay off.")
    unsupported.append("Photoreal lip sync is not claimed on this local illustrated path.")
    if not director_v2_enabled():
        unsupported.append("Director V2 is disabled by feature flag.")
    recovery = "Use Back to edit the previous stage, Retry for safe steps, or Cancel to keep accepted files."
    if missing:
        recovery = "Add the missing items listed, or skip optional ones, then continue."
    return {
        "intelligence_label": "Built-in AMICOR templates. Live AI BLOCKED. Not live model intelligence.",
        "live_ai": "BLOCKED",
        "mode": mode,
        "stage": stage,
        "stage_label": STAGE_LABELS.get(stage, stage),
        "next_action": next_action,
        "next_action_label": CUSTOMER_NEXT_ACTION.get(next_action)
        or ACTION_REGISTRY.get(next_action, {}).get("description")
        or next_action.replace("_", " "),
        "why_needed": why.get(stage, "Complete this stage to continue."),
        "expected_output": expected,
        "missing": missing,
        "unsupported": unsupported,
        "recovery": recovery,
        "completed_stages": [row["id"] for row in session.get("stage_board") or [] if row.get("status") == "completed"],
    }


class IsolatedDirectorStore:
    """Owner-scoped JSON sessions. Never writes into Creative media directories."""

    def save(self, session: dict[str, Any]) -> dict[str, Any]:
        owner_id = str(session.get("owner_id") or "").strip()
        session_id = str(session.get("id") or "").strip()
        if not owner_id or not session_id:
            raise DirectorError("INVALID_SESSION", "Director session requires owner_id and id")
        path = _session_path(owner_id, session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(session, indent=2, sort_keys=True)
        tmp = path.with_suffix(".tmp")
        with _STORE_LOCK:
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(path)
        return session

    def get(self, owner_id: str, session_id: str) -> dict[str, Any] | None:
        path = _session_path(owner_id, session_id)
        if not path.is_file():
            return None
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return None
        if str(row.get("owner_id") or "") != owner_id:
            return None
        return row

    def list(self, owner_id: str) -> list[dict[str, Any]]:
        folder = _session_path(owner_id, "x").parent
        if not folder.is_dir():
            return []
        rows = []
        for path in folder.glob("cdir_*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
            if str(row.get("owner_id") or "") == owner_id:
                rows.append(row)
        return sorted(rows, key=lambda item: str(item.get("updated_at") or ""), reverse=True)

    def append_audit(self, owner_id: str, event: dict[str, Any]) -> None:
        path = _audit_path(owner_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        safe = {
            key: event.get(key)
            for key in (
                "at",
                "owner_id",
                "session_id",
                "project_id",
                "action",
                "approval_id",
                "request_id",
                "result",
                "version",
                "error_code",
                "mode",
                "stage",
            )
        }
        with _STORE_LOCK:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(safe) + "\n")


class CreativeDirector:
    def __init__(self, store: IsolatedDirectorStore | None = None, studio_service: Any | None = None):
        self.store = store or IsolatedDirectorStore()
        self.studio = studio_service

    def require_enabled(self) -> None:
        if not director_v2_enabled():
            raise DirectorError(
                "FEATURE_DISABLED",
                "Creative Director V2 is disabled. Existing Studio behavior is unchanged.",
                http_status=409,
            )

    def _session_or_404(self, owner_id: str, session_id: str) -> dict[str, Any]:
        row = self.store.get(owner_id, session_id)
        if row is None:
            raise DirectorError("NOT_FOUND", "Director session not found", http_status=404)
        try:
            self._guard_session(row)
        except ProtectedProjectError as exc:
            raise DirectorError(exc.code, exc.message, http_status=403) from exc
        return row

    def _guard_session(self, session: dict[str, Any], *, operation: str = "director_session") -> None:
        plan = session.get("plan") or {}
        assert_not_protected(
            project_id=session.get("studio_project_id"),
            title=session.get("title") or plan.get("title"),
            metadata=session.get("metadata"),
            extra_text=json.dumps(
                {
                    "prompt": session.get("prompt"),
                    "characters": plan.get("characters"),
                    "category": session.get("category"),
                }
            ),
            operation=operation,
        )
        assert_fixture_is_original(
            session.get("title"),
            session.get("prompt"),
            plan.get("title"),
            json.dumps(plan.get("characters") or []),
        )

    def create_session(
        self,
        owner_id: str,
        *,
        prompt: str = "",
        category: str | None = None,
        mode: str = DEFAULT_MODE,
        tenant_id: str | None = None,
    ) -> dict[str, Any]:
        self.require_enabled()
        chosen_mode = str(mode or DEFAULT_MODE).strip().lower()
        if chosen_mode not in DIRECTOR_MODES:
            raise DirectorError("INVALID_MODE", "Mode must be guided, automatic, or professional")
        prompt_text = " ".join(str(prompt or "").split())[:2000]
        try:
            assert_fixture_is_original(prompt_text)
        except ProtectedProjectError as exc:
            raise DirectorError(exc.code, exc.message, http_status=403) from exc
        safety = screen_creative_text(prompt_text)
        if safety["decision"] == BLOCK:
            raise DirectorError("SAFETY_BLOCK", safety["message"], http_status=422)
        category_id = resolve_director_category(str(category or "").strip() or None)
        if str(category or "").strip() and not category_id:
            raise DirectorError("INVALID_CATEGORY", "Unknown production category")
        session = {
            "id": new_id("cdir"),
            "owner_id": owner_id,
            "tenant_id": str(tenant_id or owner_id),
            "mode": chosen_mode,
            "stage": "plan" if category_id else "idea",
            "category": category_id,
            "prompt": prompt_text,
            "title": "",
            "studio_project_id": None,
            "plan": _empty_plan(category_id, prompt_text) if category_id else None,
            "plan_version": 1 if category_id else 0,
            "approvals": [],
            "jobs": [],
            "artifacts": [],
            "library": [],
            "quality_class": "draft_placeholder",
            "missing": [] if category_id else ["production category"],
            "next_action": "update_plan" if category_id else "choose_category",
            "chat": [],
            "change_history": [],
            "metadata": {"director_v2": True, "isolated": True, "release_stop": RELEASE_STOP_ACTIVE},
            "status": "in_progress",
            "created_at": _now(),
            "updated_at": _now(),
        }
        session["stage_board"] = _stage_board(session["stage"])
        if prompt_text:
            session["chat"].append(self._assistant_turn(session, user_text=prompt_text))
        self._maybe_autorun(session)
        self.store.save(session)
        self._audit(session, action="create_session", result="ok")
        return self.present(session)

    def list_sessions(self, owner_id: str) -> list[dict[str, Any]]:
        self.require_enabled()
        rows = []
        for row in self.store.list(owner_id):
            try:
                self._guard_session(row)
            except ProtectedProjectError:
                continue
            rows.append(self.present(row, compact=True))
        return rows

    def get_session(self, owner_id: str, session_id: str) -> dict[str, Any]:
        self.require_enabled()
        return self.present(self._session_or_404(owner_id, session_id))

    def set_mode(self, owner_id: str, session_id: str, mode: str) -> dict[str, Any]:
        self.require_enabled()
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            self._apply_mode(session, mode)
            self.store.save(session)
            self._audit(session, action="set_mode", result="ok")
            return self.present(session)

    def message(self, owner_id: str, session_id: str, text: str) -> dict[str, Any]:
        self.require_enabled()
        user_text = " ".join(str(text or "").split())[:2000]
        if not user_text:
            raise DirectorError("INVALID_INPUT", "Type a short description of the project.")
        try:
            assert_fixture_is_original(user_text)
        except ProtectedProjectError as exc:
            raise DirectorError(exc.code, exc.message, http_status=403) from exc
        safety = screen_creative_text(user_text)
        if safety["decision"] == BLOCK:
            raise DirectorError("SAFETY_BLOCK", safety["message"], http_status=422)
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            session["prompt"] = user_text
            if not session.get("category"):
                guessed = self._guess_category(user_text)
                if guessed:
                    session["category"] = guessed
                    session["plan"] = _empty_plan(guessed, user_text)
                    session["plan_version"] = 1
                    session["stage"] = "plan"
                    session["next_action"] = "update_plan"
                    session["missing"] = ["confirm plan"]
            elif session["stage"] == "idea":
                session["stage"] = "intake"
            session["chat"].append({"role": "user", "text": user_text, "at": _now()})
            intent = apply_plain_language(session, user_text)
            session["chat"].append(self._assistant_turn(session, user_text=user_text, intent=intent))
            self._maybe_autorun(session)
            session["stage_board"] = _stage_board(session["stage"])
            session["updated_at"] = _now()
            self.store.save(session)
            self._audit(session, action="message", result="ok")
            return self.present(session)

    def apply_action(
        self,
        owner_id: str,
        session_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
        *,
        approval_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self.require_enabled()
        name = str(action or "").strip()
        if name == "cancel":
            _cancel_flag(owner_id, session_id).set()
        if name == "start_local_preview":
            return self._apply_start_local_preview(
                owner_id,
                session_id,
                payload or {},
                approval_id=approval_id,
                request_id=request_id,
            )
        if name == "export_deliverable" and (payload or {}).get("full_length") is True:
            with _session_lock(owner_id, session_id):
                is_movie = self._session_or_404(owner_id, session_id).get("category") == "movie"
            if is_movie:
                return self._apply_full_length_export(
                    owner_id,
                    session_id,
                    payload or {},
                    approval_id=approval_id,
                    request_id=request_id,
                )
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            if name in PAID_OR_EXTERNAL_ACTIONS:
                raise DirectorError(
                    "AUTHORIZATION_BLOCKED",
                    "Paid generation, publishing, checkout, outreach, and credential changes stay off.",
                    http_status=409,
                )
            if RELEASE_STOP_ACTIVE and (payload or {}).get("lift_release_stop") is True:
                raise DirectorError(
                    "RELEASE_STOP",
                    "Release STOP stays active. Local illustrated preview only.",
                    http_status=409,
                )
            spec = ACTION_REGISTRY.get(name)
            if spec is None:
                raise DirectorError("UNKNOWN_ACTION", "That Director action is not in the allowlist.")
            req = str(request_id or (payload or {}).get("request_id") or "").strip() or new_id("req")
            if any(job.get("request_id") == req for job in session.get("jobs") or []):
                return self.present(session)
            if spec["requires_approval"] and name in RENDER_EXPORT_ACTIONS:
                self._require_fresh_approval(session, approval_id, action=name)
            try:
                result = self._dispatch(session, name, payload or {}, request_id=req)
            except ProtectedProjectError as exc:
                raise DirectorError(exc.code, exc.message, http_status=403) from exc
            except RehearsalError as exc:
                raise DirectorError(exc.code, exc.message, http_status=exc.http_status) from exc
            except DirectorError:
                raise
            except Exception as exc:
                session["status"] = "failed"
                session["stage_board"] = _stage_board(session["stage"], failed=session["stage"])
                self.store.save(session)
                self._audit(session, action=name, result="error", error_code=type(exc).__name__, request_id=req)
                raise DirectorError("ACTION_FAILED", f"{name} failed: {type(exc).__name__}. Retry the safe step or skip optional items.") from exc
            session["updated_at"] = _now()
            session["stage_board"] = _stage_board(session["stage"])
            if name not in {"retry", "back", "cancel", "pause"} or result.get("ok") is not False:
                session.setdefault("jobs", []).append(
                    {
                        "id": new_id("cjob"),
                        "kind": name,
                        "status": "GENERATED" if result.get("ok") is not False else "ERROR",
                        "request_id": req,
                        "message": result.get("message") or "",
                        "updated_at": _now(),
                    }
                )
            self.store.save(session)
            self._audit(session, action=name, result="ok", request_id=req, approval_id=approval_id)
            presented = self.present(session)
            presented["action_result"] = result
            return presented

    def approve(self, owner_id: str, session_id: str, *, action: str, plan_version: int, effect: str) -> dict[str, Any]:
        self.require_enabled()
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            if int(session.get("plan_version") or 0) != int(plan_version):
                raise DirectorError("STALE_APPROVAL", "The plan changed. Review the new plan before approving.")
            approval = {
                "id": new_id("capprv"),
                "action": action,
                "plan_version": int(plan_version),
                "effect": effect,
                "at": _now(),
                "valid": True,
            }
            session.setdefault("approvals", []).append(approval)
            session["updated_at"] = _now()
            self.store.save(session)
            self._audit(session, action="approve", result="ok", approval_id=approval["id"])
            presented = self.present(session)
            presented["approval"] = approval
            return presented

    def artifact_file(self, owner_id: str, session_id: str, artifact_name: str) -> Path:
        """Owner-only file from isolated Director storage. Never Magical Forest media roots."""
        self.require_enabled()
        name = Path(str(artifact_name or "")).name
        if not name or name in {".", ".."}:
            raise DirectorError("NOT_FOUND", "Director artifact not found", http_status=404)
        session = self._session_or_404(owner_id, session_id)
        session_root = isolated_root().resolve()
        media_root = isolated_media_root().resolve()
        for row in reversed(session.get("artifacts") or []):
            candidate = Path(str(row.get("path") or ""))
            if candidate.name != name:
                continue
            try:
                resolved = candidate.resolve()
            except OSError as exc:
                raise DirectorError("NOT_FOUND", "Director artifact not found", http_status=404) from exc
            if not resolved.is_file():
                continue
            in_session = resolved.is_relative_to(session_root)
            in_media = resolved.is_relative_to(media_root)
            owner_ok = str(owner_id) in resolved.parts
            if not owner_ok or not (in_session or in_media):
                raise DirectorError(
                    "SHARED_STORAGE_REFUSED",
                    "Director downloads stay inside isolated synthetic storage.",
                    http_status=403,
                )
            return resolved
        raise DirectorError("NOT_FOUND", "Director artifact not found", http_status=404)

    def present(self, session: dict[str, Any], *, compact: bool = False) -> dict[str, Any]:
        guidance = _guidance(session)
        row = {
            "id": session["id"],
            "owner_id": session["owner_id"],
            "tenant_id": session.get("tenant_id"),
            "mode": session["mode"],
            "stage": session["stage"],
            "status": session.get("status"),
            "category": session.get("category"),
            "title": session.get("title"),
            "studio_project_id": session.get("studio_project_id"),
            "plan_version": session.get("plan_version"),
            "next_action": session.get("next_action"),
            "missing": session.get("missing") or [],
            "updated_at": session.get("updated_at"),
            "guidance": guidance,
            "stage_board": session.get("stage_board") or _stage_board(session["stage"]),
            "release_stop_active": RELEASE_STOP_ACTIVE,
            "intelligence": "deterministic_templates",
            "live_ai": "BLOCKED",
            "singing": "BLOCKED",
            "true_lip_sync": False,
            "capabilities": {
                "live_ai": "BLOCKED",
                "singing": "BLOCKED",
                "true_lip_sync": "BLOCKED",
                "phoneme_alignment": "owner_word_timing_import_only",
                "guided_workflow": True,
            },
            "preferences": list(session.get("preferences") or []),
            "memory": session.get("memory") or {},
            "quality_class": session.get("quality_class") or "draft_placeholder",
            "pending_full_length": bool(session.get("pending_full_length")),
        }
        if compact:
            return row
        row.update(
            {
                "prompt": session.get("prompt"),
                "plan": session.get("plan"),
                "chat": session.get("chat") or [],
                "artifacts": [self._public_artifact(session, row) for row in session.get("artifacts") or []],
                "jobs": session.get("jobs") or [],
                "approvals": [
                    {key: item.get(key) for key in ("id", "action", "plan_version", "effect", "at", "valid")}
                    for item in session.get("approvals") or []
                ],
                "action_registry": ACTION_REGISTRY,
                "beginner_demo": session.get("beginner_demo") or False,
                "library": self._public_library(session),
                "quality_class": session.get("quality_class") or "draft_placeholder",
            }
        )
        return row

    def _public_artifact(self, session: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
        public = dict(row)
        name = Path(str(row.get("path") or row.get("name") or "")).name
        if name:
            public["name"] = name
            public["download"] = f"/api/nova/creative/director/v2/sessions/{session['id']}/artifacts/{name}"
        return public

    def _public_library(self, session: dict[str, Any]) -> list[dict[str, Any]]:
        from app.core.nova.creative_studio.director_library import public_library

        return public_library(session)

    def ingest_library(
        self,
        owner_id: str,
        session_id: str,
        *,
        data: bytes,
        filename: str,
        role: str,
        authorized: bool,
    ) -> dict[str, Any]:
        self.require_enabled()
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            from app.core.nova.creative_studio.director_library import imported_quality_class, ingest_bytes

            row = ingest_bytes(session, data=data, filename=filename, role=role, authorized=authorized)
            if session.get("stage") == "rendering":
                session["preview_epoch"] = int(session.get("preview_epoch") or 0) + 1
                self._release_stale_render(session)
            session["quality_class"] = imported_quality_class(session)
            self._refresh_media_gate(session)
            session["stage_board"] = _stage_board(session["stage"])
            session["updated_at"] = _now()
            session.setdefault("jobs", []).append(
                {
                    "id": new_id("cjob"),
                    "kind": "assign_media",
                    "status": "GENERATED",
                    "request_id": new_id("req"),
                    "message": f"Imported {row.get('name')} as {row.get('role')}.",
                    "updated_at": _now(),
                }
            )
            self.store.save(session)
            self._audit(session, action="assign_media", result="ok")
            presented = self.present(session)
            presented["imported"] = {key: row.get(key) for key in ("id", "role", "name", "kind", "quality_class")}
            presented["action_result"] = {
                "ok": True,
                "message": f"Imported {row.get('name')} as {row.get('role')}. User-imported media.",
            }
            return presented

    def library_file(self, owner_id: str, session_id: str, asset_id: str) -> Path:
        self.require_enabled()
        session = self._session_or_404(owner_id, session_id)
        from app.core.nova.creative_studio.director_library import library_file as resolve_library_file

        return resolve_library_file(session, asset_id)

    def _assign_media(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        from app.core.nova.creative_studio.director_library import (
            ROLE_SPEC,
            imported_quality_class,
            library_rows,
            public_library,
            recommended_missing,
            _bind_plan,
            _unbind_role,
        )

        asset_id = str(payload.get("asset_id") or "").strip()
        if not asset_id:
            return {
                "ok": True,
                "message": "Use the library form to import an original still, footage, or authorized audio.",
                "recommended_media": recommended_missing(session),
            }
        match = next((row for row in library_rows(session) if str(row.get("id") or "") == asset_id), None)
        if match is None:
            raise DirectorError("NOT_FOUND", "Director library file not found", http_status=404)
        role = str(payload.get("role") or match.get("role") or "").strip().lower()
        if role:
            spec = ROLE_SPEC.get(role)
            if spec is None:
                raise DirectorError("INVALID_ROLE", "Choose a library role such as product, presenter, soundtrack, or footage.")
            if spec["kind"] != match.get("kind") or str(match.get("suffix") or "") not in spec["suffixes"]:
                raise DirectorError(
                    "INVALID_ROLE",
                    f"That file cannot be used as {role}. Import a matching {spec['kind']} file instead.",
                )
            previous = str(match.get("role") or "")
            if previous and previous != role:
                _unbind_role(session, previous)
            match["role"] = role
            for index, row in enumerate(session.get("library") or []):
                if str(row.get("id") or "") == asset_id:
                    session["library"][index] = match
                    break
            _bind_plan(session, match)
        aspect = str(payload.get("aspect") or "").strip()
        crop = payload.get("crop") if isinstance(payload.get("crop"), dict) else None
        scene_id = str(payload.get("scene_id") or "").strip()
        if aspect or crop or scene_id:
            plan = session.setdefault("plan", {})
            assignments = [
                item
                for item in (plan.get("media_assignments") or [])
                if str(item.get("asset_id") or "") != asset_id
            ]
            assignments.append(
                {
                    "asset_id": asset_id,
                    "role": match.get("role"),
                    "scene_id": scene_id or None,
                    "aspect": aspect or None,
                    "crop": crop,
                }
            )
            plan["media_assignments"] = assignments
        session["quality_class"] = imported_quality_class(session)
        if session.get("stage") == "rendering":
            session["preview_epoch"] = int(session.get("preview_epoch") or 0) + 1
            self._release_stale_render(session)
        self._refresh_media_gate(session)
        return {
            "ok": True,
            "message": f"Assigned {match.get('name')} as {match.get('role')}. User-imported media.",
            "library": public_library(session),
            "quality_class": session["quality_class"],
        }

    def _refresh_media_gate(self, session: dict[str, Any]) -> None:
        rights = (session.get("plan") or {}).get("rights") or {}
        if rights.get("original_or_cleared") is not True or not session.get("studio_project_id"):
            return
        from app.core.nova.creative_studio.director_library import recommended_missing

        recommended = recommended_missing(session)
        if recommended:
            session["library_hint"] = recommended
        else:
            session.pop("library_hint", None)
        # Preflight and approved_render: unlock or re-block professional media.
        # Do not rewind review, export, delivery, or an in-flight render.
        if str(session.get("stage") or "") in {"preflight", "approved_render"}:
            self._validate_missing(session)

    def _apply_mode(self, session: dict[str, Any], mode: str) -> dict[str, Any]:
        chosen = str(mode or "").strip().lower()
        if chosen not in DIRECTOR_MODES:
            raise DirectorError("INVALID_MODE", "Mode must be guided, automatic, or professional")
        previous = session["mode"]
        session["mode"] = chosen
        session["updated_at"] = _now()
        session.setdefault("change_history", []).append({"at": _now(), "field": "mode", "from": previous, "to": chosen})
        session.setdefault("chat", []).append(
            {
                "role": "assistant",
                "text": (
                    f"Switched to {chosen.title()} mode. Your project stays the same. "
                    "Guidance changed; authorization did not. Paid generation and publishing stay off."
                ),
                "at": _now(),
            }
        )
        return session

    def _dispatch(self, session: dict[str, Any], action: str, payload: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        if action == "set_mode":
            self._apply_mode(session, str(payload.get("mode") or ""))
            return {"ok": True, "message": f"Mode is {session['mode']}.", "mode": session["mode"]}
        if action == "update_plan":
            return self._update_plan(session, payload)
        if action == "capture_intent":
            return self._capture_intent(session, payload)
        if action == "create_project":
            return self._create_studio_project(session, payload)
        if action == "generate_script":
            return self._generate_script(session)
        if action == "generate_storyboard":
            return self._generate_storyboard(session)
        if action == "acknowledge_rights":
            return self._acknowledge_rights(session, payload)
        if action == "validate_missing":
            return self._validate_missing(session)
        if action == "propose_soundtrack":
            return self._propose_soundtrack(session)
        if action == "revise_scene":
            return self._revise_scene(session, payload)
        if action == "assign_media":
            return self._assign_media(session, payload)
        if action == "start_local_preview":
            return self._start_local_preview(session, payload)
        if action == "poll_status":
            return {"ok": True, "message": "Status restored from saved Director state.", "stage": session["stage"]}
        if action == "export_deliverable":
            return self._export_deliverable(session, payload)
        if action == "cancel":
            session["status"] = "cancelled"
            session["pending_full_length"] = False
            has_file = any(
                row.get("path") or row.get("name") or row.get("filename")
                for row in session.get("artifacts") or []
            )
            if session.get("stage") == "rendering":
                session["preview_epoch"] = int(session.get("preview_epoch") or 0) + 1
                session["stage"] = "review_revise" if has_file else "approved_render"
                session["next_action"] = "resume_or_export" if has_file else "start_local_preview"
            elif has_file:
                session["next_action"] = "resume_or_export"
            elif session.get("stage") == "approved_render":
                session["next_action"] = "start_local_preview"
            else:
                session["next_action"] = "resume_or_export"
            session["stage_board"] = _stage_board(session["stage"])
            return {"ok": True, "message": "Cancelled. Accepted files were kept."}
        if action == "pause":
            session["status"] = "paused"
            session["pending_full_length"] = False
            if session.get("stage") == "rendering":
                has_file = any(
                    row.get("path") or row.get("name") or row.get("filename")
                    for row in session.get("artifacts") or []
                )
                session["stage"] = "review_revise" if has_file else "approved_render"
                session["next_action"] = "resume_or_export" if has_file else "start_local_preview"
            session["stage_board"] = _stage_board(session["stage"])
            return {"ok": True, "message": "Paused. Refresh or sign in again to resume this project."}
        if action == "back":
            session["pending_full_length"] = False
            _cancel_flag(str(session.get("owner_id") or ""), str(session.get("id") or "")).clear()
            current = session.get("stage") or "idea"
            index = DIRECTOR_STAGES.index(current) if current in DIRECTOR_STAGES else 0
            if index <= 0:
                return {"ok": True, "message": "Already at the first stage."}
            previous = DIRECTOR_STAGES[index - 1]
            skip = {"rendering"}
            while previous in skip and index > 1:
                index -= 1
                previous = DIRECTOR_STAGES[index - 1]
            session["stage"] = previous
            session["status"] = "active"
            session["next_action"] = STAGE_NEXT_ACTION.get(previous, "resume")
            session["stage_board"] = _stage_board(previous)
            return {
                "ok": True,
                "message": f"Returned to {STAGE_LABELS.get(previous, previous)}. Accepted files were kept.",
            }
        if action == "retry":
            last_failed = None
            meta = {"retry", "back", "cancel", "pause"}
            for job in reversed(session.get("jobs") or []):
                kind = str(job.get("kind") or "").strip()
                if str(job.get("status") or "") == "ERROR" and kind not in meta:
                    last_failed = kind
                    break
            name = last_failed or str(session.get("next_action") or "").strip()
            if name in RENDER_EXPORT_ACTIONS or name in PAID_OR_EXTERNAL_ACTIONS:
                return {
                    "ok": False,
                    "message": "Preview and export still need a fresh approval. Use Approve, then continue.",
                }
            if name in ACTION_REGISTRY and name not in {"retry", "back", "cancel", "pause"}:
                owner_id = str(session.get("owner_id") or "")
                session_id = str(session.get("id") or "")
                if (
                    _cancel_flag(owner_id, session_id).is_set()
                    and str(session.get("stage") or "") == "rendering"
                    and str(session.get("status") or "") == "in_progress"
                ):
                    return {"ok": True, "message": "Cancelled. Accepted files were kept."}
                session["status"] = "active"
                _cancel_flag(owner_id, session_id).clear()
                return self._dispatch(session, name, payload, request_id=request_id)
            return {"ok": True, "message": "Nothing to retry. Continue from the next step shown."}
        if action == "rehearsal_copy":
            result = create_rehearsal_copy(
                session,
                owner_id=str(session.get("owner_id") or ""),
                authorize_owner_rehearsal=payload.get("authorize_owner_rehearsal") is True,
                confirm_fictional_only=payload.get("confirm_fictional_only") is True,
            )
            session.setdefault("rehearsal_copies", []).append(
                {"id": result["rehearsal_id"], "at": _now(), "source_session_id": result["source_session_id"]}
            )
            return result
        if action == "rehearsal_rollback":
            rehearsal_id = str(payload.get("rehearsal_id") or "").strip()
            if not rehearsal_id:
                raise DirectorError("INVALID_INPUT", "rehearsal_id is required")
            result = rollback_rehearsal_copy(str(session.get("owner_id") or ""), rehearsal_id)
            copies = [row for row in session.get("rehearsal_copies") or [] if row.get("id") != rehearsal_id]
            session["rehearsal_copies"] = copies
            return result
        raise DirectorError("UNKNOWN_ACTION", "That Director action is not in the allowlist.")

    def _update_plan(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        category = resolve_director_category(str(payload.get("category") or session.get("category") or "").strip())
        if not category or category not in DIRECTOR_CATEGORIES:
            raise DirectorError("INVALID_CATEGORY", "Choose one of the supported production types.")
        assert_fixture_is_original(payload.get("title"), payload.get("prompt"), json.dumps(payload.get("characters") or []))
        if not session.get("plan") or session.get("category") != category:
            session["plan"] = _empty_plan(category, session.get("prompt") or "")
        plan = deepcopy(session["plan"])
        session["category"] = category
        if payload.get("title"):
            plan["title"] = str(payload["title"]).strip()[:200]
            session["title"] = plan["title"]
        if payload.get("audience"):
            plan["audience"] = str(payload["audience"]).strip()[:300]
        if payload.get("style"):
            plan["style"] = str(payload["style"]).strip()[:120]
        if payload.get("prompt"):
            session["prompt"] = str(payload["prompt"]).strip()[:2000]
            plan["prompt"] = session["prompt"]
        if payload.get("creative_intent"):
            plan["creative_intent"] = str(payload["creative_intent"]).strip()[:2000]
        if payload.get("characters"):
            characters = payload["characters"]
            if not isinstance(characters, list):
                raise DirectorError("INVALID_INPUT", "characters must be a list")
            if len(characters) > 2000:
                raise DirectorError("CAST_LIMIT", "Show the engine limit instead of dropping cast silently.")
            plan["characters"] = characters
        if "duration_seconds" in payload and payload["duration_seconds"] is not None:
            try:
                duration = int(payload["duration_seconds"])
            except (TypeError, ValueError) as exc:
                raise DirectorError("INVALID_INPUT", "duration_seconds must be an integer") from exc
            plan["duration_seconds"] = max(1, min(duration, plan_duration_cap(category)))
        plan["version"] = int(plan.get("version") or 1) + 1
        session["plan"] = plan
        session["plan_version"] = int(session.get("plan_version") or 0) + 1
        for approval in session.get("approvals") or []:
            approval["valid"] = False
        session["stage"] = "plan"
        session["next_action"] = "generate_script" if session.get("studio_project_id") else "create_project"
        session["missing"] = []
        session["status"] = "in_progress"
        return {"ok": True, "message": "Plan updated. Review it, then start the private project.", "plan": plan, "plan_version": session["plan_version"]}

    def _create_studio_project(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        if not session.get("category") or not session.get("plan"):
            raise DirectorError("PLAN_REQUIRED", "Choose a production type and review the plan first.")
        title = str(payload.get("title") or session.get("title") or session["plan"].get("title") or session.get("prompt") or "Untitled Director project").strip()[:200]
        client_id = str(payload.get("studio_project_id") or payload.get("project_id") or "").strip()
        existing_id = str(session.get("studio_project_id") or "").strip() or None
        refuse_protected_reference_before_lookup(
            project_id=client_id or existing_id,
            title=title,
            extra_text=session.get("prompt"),
            metadata=session.get("metadata") if isinstance(session.get("metadata"), dict) else None,
            operation="create_project",
        )
        assert_fixture_is_original(title, session.get("prompt"))
        if client_id and client_id != str(existing_id or ""):
            raise DirectorError(
                "ISOLATED_PROJECT_REQUIRED",
                "Director review cannot attach an existing shared Studio project id.",
                http_status=403,
            )
        spec = DIRECTOR_CATEGORIES[session["category"]]
        session["title"] = title
        session["plan"]["title"] = title
        if existing_id and self.studio is not None:
            try:
                self.studio.update_project(
                    session["owner_id"],
                    existing_id,
                    {
                        "title": title,
                        "project_type": spec["studio_project_type"],
                        "platform": spec["platform"],
                        "objective": session.get("prompt") or title,
                        "audience": session["plan"].get("audience") or "",
                    },
                )
            except CreativeStudioError as exc:
                if exc.code == "NOT_FOUND" or int(getattr(exc, "http_status", 0) or 0) == 404:
                    session["studio_project_id"] = None
                    existing_id = None
                else:
                    raise DirectorError(
                        "STUDIO_UPDATE_FAILED",
                        f"The Studio project could not be updated. {exc.message}",
                    ) from exc
            else:
                session["stage"] = "script_storyboard"
                session["next_action"] = "generate_script"
                return {
                    "ok": True,
                    "message": "Using the existing private Studio project. Title and plan metadata were updated; the project was not duplicated.",
                    "studio_project_id": existing_id,
                }
        if existing_id and self.studio is None:
            session["stage"] = "script_storyboard"
            session["next_action"] = "generate_script"
            return {
                "ok": True,
                "message": "Using the existing private Studio project. Title and plan metadata were updated; the project was not duplicated.",
                "studio_project_id": existing_id,
            }
        if self.studio is not None:
            created = self.studio.create_project(
                session["owner_id"],
                {
                    "title": title,
                    "project_type": spec["studio_project_type"],
                    "platform": spec["platform"],
                    "objective": session.get("prompt") or title,
                    "audience": session["plan"].get("audience") or "",
                    "tone": "clear",
                    "duration_target": 30 if spec["studio_project_type"] in {"short_video", "promo_video", "explainer"} else None,
                },
            )
            session["studio_project_id"] = created["id"]
            message = "Private Studio project created. Nothing was published."
        else:
            session["studio_project_id"] = session["studio_project_id"] or new_id("cproj")
            message = "Isolated Director project created without a shared database write."
        session["stage"] = "script_storyboard"
        session["next_action"] = "generate_script"
        return {"ok": True, "message": message, "studio_project_id": session["studio_project_id"]}

    def _generate_script(self, session: dict[str, Any]) -> dict[str, Any]:
        spec = DIRECTOR_CATEGORIES.get(session.get("category") or "")
        if not spec:
            raise DirectorError("PLAN_REQUIRED", "Choose a production type first.")
        pack = generate_content_pack(
            topic=session.get("title") or session.get("prompt") or spec["label"],
            audience=(session.get("plan") or {}).get("audience") or "small businesses",
            objective=session.get("prompt") or spec["label"],
            tone="clear",
            platform=spec["platform"],
            cta="Visit the fictional brand page listed in the captions.",
            duration_target=30,
            brand_name=(session.get("plan") or {}).get("title") or "Fictional Studio Brand",
        )
        assert_fixture_is_original(pack.get("short_script"), pack.get("voiceover_script"))
        session.setdefault("artifacts", []).append({"kind": "script", "content": pack["short_script"], "at": _now()})
        session["plan"]["script"] = pack["short_script"]
        session["stage"] = "script_storyboard"
        session["next_action"] = "generate_storyboard"
        if self.studio is not None and session.get("studio_project_id"):
            refuse_protected_reference_before_lookup(
                project_id=str(session.get("studio_project_id") or ""),
                title=session.get("title") or session.get("prompt"),
                extra_text=pack.get("short_script"),
                operation="generate_script",
            )
            try:
                self.studio.generate_script(session["owner_id"], session["studio_project_id"])
            except Exception:
                # Existing generator may refuse some project types; keep Director script.
                pass
        return {"ok": True, "message": "Original planning script ready.", "script": pack["short_script"]}

    def _capture_intent(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        text = str(payload.get("intent") or payload.get("text") or payload.get("prompt") or "").strip()[:2000]
        if not text:
            raise DirectorError("INVALID_INPUT", "Describe the story you want to make.")
        assert_fixture_is_original(text)
        plan = session.get("plan")
        if plan is None:
            if session.get("category"):
                plan = _empty_plan(str(session["category"]), text)
            else:
                plan = {"version": 1, "title": "", "prompt": text, "scenes": [], "characters": []}
            session["plan"] = plan
        plan["creative_intent"] = text
        session["prompt"] = session.get("prompt") or text
        session["plan_version"] = int(session.get("plan_version") or 1) + 1
        for approval in session.get("approvals") or []:
            approval["valid"] = False
        current = str(session.get("next_action") or "")
        if not session.get("category"):
            session["next_action"] = "update_plan"
        elif current in {"", "choose_category", "update_plan"}:
            session["next_action"] = "generate_script" if session.get("studio_project_id") else "create_project"
        return {
            "ok": True,
            "message": "Creative intent stored on the editable plan. Live AI planning is BLOCKED; this is not autonomous completion.",
            "live_ai": "BLOCKED",
            "plan": plan,
        }

    def _generate_storyboard(self, session: dict[str, Any]) -> dict[str, Any]:
        from app.core.nova.creative_studio.director_motion import timed_speech_cues
        from app.core.nova.creative_studio.director_performance import (
            attributed_story_lines,
            build_shot_plan,
            insert_reaction_pauses,
            overlay_shot_edits,
            production_scenes,
            scene_pause_map,
        )

        plan = session.get("plan") or {}
        characters = list(plan.get("characters") or [])
        duration = float(plan.get("duration_seconds") or 30)
        title = str(plan.get("title") or session.get("title") or session.get("prompt") or "Harbor Tide")
        if not any(str(row.get("dialogue") or "").strip() for row in plan.get("scenes") or []):
            plan["scenes"] = production_scenes(characters, duration=duration, title=title)
        scenes = plan.get("scenes") or []
        dialogue = [str(row.get("dialogue") or row.get("description") or "").strip() for row in scenes]
        dialogue = [line for line in dialogue if line] or attributed_story_lines(characters, title=title)
        timed = insert_reaction_pauses(
            timed_speech_cues([], dialogue, duration, characters=characters),
            after=scene_pause_map(scenes),
        )
        generated = build_shot_plan(duration=duration, captions=timed, characters=characters, title=title)
        plan["shots"] = overlay_shot_edits(plan.get("shots"), generated)
        plan["spoken_cues"] = [{"start": start, "end": end, "text": text} for start, end, text in timed]
        session["plan"] = plan
        session["plan_version"] = int(session.get("plan_version") or 1) + 1
        for approval in session.get("approvals") or []:
            approval["valid"] = False
        session.setdefault("artifacts", []).append({"kind": "storyboard", "scenes": scenes, "shots": plan["shots"], "at": _now()})
        session["stage"] = "assets_rights"
        session["next_action"] = "acknowledge_rights"
        session["missing"] = ["rights acknowledgment"]
        return {
            "ok": True,
            "message": "Storyboard beats, shot kinds, and spoken cues are ready. Confirm original/cleared rights before preview. Live AI planning is BLOCKED.",
            "scenes": scenes,
            "shots": plan["shots"],
            "live_ai": "BLOCKED",
        }

    def _acknowledge_rights(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("original_or_cleared") is not True:
            raise DirectorError("RIGHTS_REQUIRED", "Confirm the fixtures are original or rights-cleared before continuing.")
        plan = session.setdefault("plan", {})
        plan.setdefault("rights", {})
        plan["rights"]["original_or_cleared"] = True
        plan["rights"]["consent_acknowledged"] = bool(payload.get("consent_acknowledged"))
        plan["rights"]["acknowledged_at"] = _now()
        session["stage"] = "preflight"
        session["next_action"] = "validate_missing"
        session["missing"] = []
        return {"ok": True, "message": "Rights recorded. Publishing stays off."}

    def _validate_missing(self, session: dict[str, Any]) -> dict[str, Any]:
        missing = []
        if not session.get("category"):
            missing.append("production category")
        if not (session.get("plan") or {}).get("title") and not session.get("title"):
            missing.append("project title")
        rights = (session.get("plan") or {}).get("rights") or {}
        if rights.get("original_or_cleared") is not True:
            missing.append("rights acknowledgment")
        if not session.get("studio_project_id"):
            missing.append("private Studio project")
        from app.core.nova.creative_studio.director_library import recommended_missing

        recommended = recommended_missing(session)
        if recommended:
            session["library_hint"] = recommended
        else:
            session.pop("library_hint", None)
        if session.get("mode") == "professional" and recommended:
            missing.extend(recommended)
        session["capability_blocks"] = {
            "live_ai": "BLOCKED",
            "singing": "BLOCKED",
            "true_lip_sync": "BLOCKED",
        }
        session["missing"] = missing
        if missing:
            if "private Studio project" in missing:
                session["next_action"] = "create_project"
            elif "rights acknowledgment" in missing:
                session["next_action"] = "acknowledge_rights"
            elif recommended:
                session["next_action"] = "assign_media"
            else:
                session["next_action"] = "acknowledge_rights"
            session["stage"] = "preflight"
            return {
                "ok": True,
                "ready": False,
                "missing": missing,
                "recommended_media": recommended,
                "message": "Missing items must be completed before a local preview.",
            }
        session["stage"] = "approved_render"
        session["next_action"] = "start_local_preview"
        message = "Preflight passed for a local illustrated preview. Approve render to continue."
        if recommended:
            message += " Import original media to replace the labeled draft placeholder. Missing: " + "; ".join(recommended)
        return {"ok": True, "ready": True, "missing": [], "recommended_media": recommended, "message": message}

    def _propose_soundtrack(self, session: dict[str, Any]) -> dict[str, Any]:
        from app.core.nova.creative_studio.director_media import write_score_wav

        duration = float((session.get("plan") or {}).get("duration_seconds") or 30)
        duration = min(max(duration, 2.0), 180.0)
        folder = isolated_media_root() / session["owner_id"] / session["id"] / "audio"
        path = folder / f"proposed-score-{session.get('plan_version') or 1}.wav"
        if path.exists():
            path = folder / f"proposed-score-{uuid4().hex[:8]}.wav"
        info = write_score_wav(path, seconds=duration, mood="bright", genre="cinematic")
        session.setdefault("artifacts", []).append(
            {
                "kind": "audio",
                "path": str(path),
                "sha256": None,
                "at": _now(),
                "paid_provider_charges": False,
                "original_music_generated": True,
            }
        )
        session["stage"] = "scene_timeline"
        session["next_action"] = "validate_missing"
        return {"ok": True, "message": "Original local soundtrack proposed. No paid music provider.", **info}

    def _revise_scene(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        plan = session.get("plan") or {}
        scenes = list(plan.get("scenes") or [])
        try:
            index = int(payload.get("index"))
        except (TypeError, ValueError) as exc:
            raise DirectorError("INVALID_INPUT", "Scene index is required") from exc
        target = next((row for row in scenes if int(row.get("index") or 0) == index), None)
        if target is None:
            raise DirectorError("NOT_FOUND", "That scene is not on this plan", http_status=404)
        heading = str(payload["heading"]).strip()[:120] if payload.get("heading") else None
        description = str(payload["description"]).strip()[:1000] if payload.get("description") else None
        dialogue = str(payload["dialogue"]).strip()[:600] if payload.get("dialogue") is not None else None
        assert_fixture_is_original(heading, description, dialogue)
        safety = screen_creative_text(
            heading if heading is not None else target.get("heading"),
            description if description is not None else target.get("description"),
            dialogue if dialogue is not None else target.get("dialogue"),
        )
        if safety["decision"] == BLOCK:
            raise DirectorError("SAFETY_BLOCK", safety["message"], http_status=422)
        before = deepcopy(target)
        if heading:
            target["heading"] = heading
        if description:
            target["description"] = description
        if dialogue is not None:
            target["dialogue"] = dialogue
        plan["scenes"] = scenes
        session["plan"] = plan
        session["plan_version"] = int(session.get("plan_version") or 1) + 1
        for approval in session.get("approvals") or []:
            approval["valid"] = False
        from app.core.nova.creative_studio.director_intents import route_after_plan_edit

        route_after_plan_edit(session)
        diff = {"index": index, "before": before, "after": target, "unrelated_scenes_preserved": True}
        session.setdefault("change_history", []).append({"at": _now(), "field": "scene", "diff": diff})
        return {"ok": True, "message": "Scene updated. Unrelated scenes were kept. Re-approve before render.", "diff": diff}

    def _apply_start_local_preview(
        self,
        owner_id: str,
        session_id: str,
        payload: dict[str, Any],
        *,
        approval_id: str | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        """Encode without holding the session lock so cancel can land mid-preview."""
        from app.core.nova.creative_studio.director_acceptance import movie_preview_seconds, render_category_preview
        from app.core.nova.creative_studio.director_media import DirectorMediaError

        req = str(request_id or payload.get("request_id") or "").strip() or new_id("req")
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            if RELEASE_STOP_ACTIVE and payload.get("lift_release_stop") is True:
                raise DirectorError(
                    "RELEASE_STOP",
                    "Release STOP stays active. Local illustrated preview only.",
                    http_status=409,
                )
            spec = ACTION_REGISTRY.get("start_local_preview")
            if spec is None:
                raise DirectorError("UNKNOWN_ACTION", "That Director action is not in the allowlist.")
            if any(job.get("request_id") == req for job in session.get("jobs") or []):
                return self.present(session)
            if spec["requires_approval"]:
                self._require_fresh_approval(session, approval_id, action="start_local_preview")
            rights = (session.get("plan") or {}).get("rights") or {}
            if rights.get("original_or_cleared") is not True:
                raise DirectorError("RIGHTS_REQUIRED", "Confirm original or rights-cleared fixtures before preview.")
            if not session.get("studio_project_id"):
                raise DirectorError("NOT_READY", "Create the private Studio project before a local preview.")
            from app.core.nova.creative_studio.director_library import recommended_missing

            recommended = recommended_missing(session)
            if session.get("mode") == "professional" and recommended:
                raise DirectorError(
                    "MEDIA_REQUIRED",
                    "Professional preview needs an imported original still, footage, or authorized audio: "
                    + "; ".join(recommended),
                    http_status=409,
                )
            if session.get("stage") == "rendering" and session.get("status") == "in_progress":
                return self.present(session)
            session["preview_epoch"] = int(session.get("preview_epoch") or 0) + 1
            session["stage"] = "rendering"
            session["status"] = "in_progress"
            session["pending_full_length"] = False
            session["stage_board"] = _stage_board("rendering")
            session["updated_at"] = _now()
            self.store.save(session)
            _cancel_flag(owner_id, session_id).clear()
            working = deepcopy(session)
            kwargs: dict[str, Any] = {}
            if session.get("category") == "movie":
                kwargs["longform_seconds"] = movie_preview_seconds()
        try:
            result = render_category_preview(working, isolated_media_root(), **kwargs)
        except ProtectedProjectError as exc:
            with _session_lock(owner_id, session_id):
                session = self._session_or_404(owner_id, session_id)
                if self._preview_is_current(session, working):
                    if not self._mark_preview_cancelled(session, owner_id, session_id):
                        self._mark_preview_failed(session)
                    self.store.save(session)
                    self._audit(session, action="start_local_preview", result="error", error_code=exc.code, request_id=req)
            raise DirectorError(exc.code, exc.message, http_status=403) from exc
        except DirectorMediaError as exc:
            with _session_lock(owner_id, session_id):
                session = self._session_or_404(owner_id, session_id)
                current = self._preview_is_current(session, working)
                if current and session.get("status") == "in_progress":
                    cancelled = self._mark_preview_cancelled(session, owner_id, session_id)
                    if not cancelled:
                        self._mark_preview_failed(session)
                    self.store.save(session)
                    self._audit(
                        session,
                        action="start_local_preview",
                        result="error",
                        error_code=exc.code,
                        request_id=req,
                    )
                    if cancelled:
                        presented = self.present(session)
                        presented["action_result"] = {
                            "ok": True,
                            "message": "Cancelled. Accepted files were kept.",
                            "artifacts": session.get("artifacts") or [],
                        }
                        return presented
                if not current:
                    presented = self.present(session)
                    presented["action_result"] = {
                        "ok": True,
                        "message": "Local preview finished. Your later edits were kept.",
                        "artifacts": session.get("artifacts") or [],
                    }
                    return presented
            raise DirectorError(
                exc.code or "ACTION_FAILED",
                exc.message or "Local preview failed. Retry the safe step.",
                http_status=409,
            ) from exc
        except DirectorError as exc:
            with _session_lock(owner_id, session_id):
                session = self._session_or_404(owner_id, session_id)
                if self._preview_is_current(session, working) and session.get("status") == "in_progress":
                    if not self._mark_preview_cancelled(session, owner_id, session_id):
                        self._mark_preview_failed(session)
                    self.store.save(session)
                    self._audit(session, action="start_local_preview", result="error", error_code=exc.code, request_id=req)
            raise
        except Exception as exc:
            with _session_lock(owner_id, session_id):
                session = self._session_or_404(owner_id, session_id)
                if self._preview_is_current(session, working) and session.get("status") == "in_progress":
                    if not self._mark_preview_cancelled(session, owner_id, session_id):
                        self._mark_preview_failed(session)
                    self.store.save(session)
                    self._audit(
                        session,
                        action="start_local_preview",
                        result="error",
                        error_code=type(exc).__name__,
                        request_id=req,
                    )
            raise DirectorError(
                "ACTION_FAILED",
                f"start_local_preview failed: {type(exc).__name__}. Retry the safe step or skip optional items.",
            ) from exc
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            artifacts = result.get("artifacts") or []
            plan_changed = int(session.get("plan_version") or 0) != int(working.get("plan_version") or 0)
            stale = not self._preview_is_current(session, working)
            if stale:
                result = {
                    "ok": True,
                    "message": "Local preview finished. Your later edits were kept.",
                    "artifacts": session.get("artifacts") or [],
                }
            if not stale:
                cancelled = self._mark_preview_cancelled(session, owner_id, session_id)
            else:
                cancelled = False
            if cancelled:
                result = {
                    "ok": True,
                    "message": "Cancelled. Accepted files were kept.",
                    "artifacts": session.get("artifacts") or [],
                }
            elif stale:
                pass
            elif session.get("status") == "paused":
                if plan_changed:
                    result = {
                        "ok": True,
                        "message": "Paused. Later edits were kept.",
                        "artifacts": session.get("artifacts") or [],
                    }
                else:
                    if artifacts:
                        _merge_file_artifacts(session, artifacts)
                    has_file = any(
                        row.get("path") or row.get("name") or row.get("filename")
                        for row in session.get("artifacts") or []
                    )
                    if has_file:
                        session["stage"] = "review_revise"
                        session["status"] = "in_progress"
                        session["next_action"] = "export_deliverable"
                    else:
                        if session.get("stage") == "rendering":
                            session["stage"] = "approved_render"
                        session["next_action"] = "start_local_preview"
                    result = {
                        "ok": True,
                        "message": "Paused. Accepted files were kept." if has_file else "Paused. Start the local preview when you are ready.",
                        "artifacts": session.get("artifacts") or [],
                    }
            elif plan_changed or session.get("stage") != "rendering":
                result = {
                    "ok": True,
                    "message": "Local preview finished. Your later edits were kept.",
                    "artifacts": session.get("artifacts") or [],
                }
            else:
                _merge_file_artifacts(session, artifacts)
                quality = result.get("quality") or {}
                session["quality_class"] = (
                    quality.get("quality_class") or session.get("quality_class") or "draft_placeholder"
                )
                session["stage"] = "review_revise"
                session["next_action"] = "export_deliverable"
                session["status"] = "in_progress"
            session["updated_at"] = _now()
            session["stage_board"] = _stage_board(session["stage"])
            session.setdefault("jobs", []).append(
                {
                    "id": new_id("cjob"),
                    "kind": "start_local_preview",
                    "status": "GENERATED",
                    "request_id": req,
                    "message": result.get("message") or "",
                    "updated_at": _now(),
                }
            )
            self.store.save(session)
            self._audit(session, action="start_local_preview", result="ok", request_id=req, approval_id=approval_id)
            presented = self.present(session)
            presented["action_result"] = result
            return presented

    def _preview_is_current(self, session: dict[str, Any], working: dict[str, Any]) -> bool:
        if int(session.get("preview_epoch") or 0) != int(working.get("preview_epoch") or 0):
            return False
        if int(session.get("plan_version") or 0) != int(working.get("plan_version") or 0):
            return False
        return True

    def _mark_preview_failed(self, session: dict[str, Any], *, action: str | None = None) -> None:
        if session.get("stage") != "rendering" or session.get("status") != "in_progress":
            return
        session["status"] = "failed"
        has_file = any(
            row.get("path") or row.get("name") or row.get("filename") for row in session.get("artifacts") or []
        )
        if action == "export_deliverable" and has_file:
            session["stage"] = "review_revise"
            session["next_action"] = "export_deliverable"
            session["pending_full_length"] = True
        else:
            session["stage"] = "approved_render"
            session["next_action"] = "start_local_preview"
        session["stage_board"] = _stage_board(session["stage"], failed=session["stage"])

    def _mark_preview_cancelled(self, session: dict[str, Any], owner_id: str, session_id: str) -> bool:
        if not (_cancel_flag(owner_id, session_id).is_set() or session.get("status") == "cancelled"):
            return False
        session["status"] = "cancelled"
        session["pending_full_length"] = False
        has_file = any(
            row.get("path") or row.get("name") or row.get("filename") for row in session.get("artifacts") or []
        )
        if session.get("stage") == "rendering":
            session["stage"] = "review_revise" if has_file else "approved_render"
        session["next_action"] = "resume_or_export" if has_file else "start_local_preview"
        session["stage_board"] = _stage_board(session["stage"])
        return True

    def _release_stale_render(self, session: dict[str, Any]) -> None:
        """Leave rendering/in_progress when an in-flight encode must not commit."""
        if session.get("stage") != "rendering" or session.get("status") != "in_progress":
            return
        has_file = any(
            row.get("path") or row.get("name") or row.get("filename") for row in session.get("artifacts") or []
        )
        session["status"] = "in_progress" if has_file else "active"
        session["stage"] = "review_revise" if has_file else "approved_render"
        session["next_action"] = "resume_or_export" if has_file else "start_local_preview"
        session["stage_board"] = _stage_board(session["stage"])

    def _start_local_preview(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        from app.core.nova.creative_studio.director_acceptance import movie_preview_seconds, render_category_preview

        if RELEASE_STOP_ACTIVE and payload.get("lift_release_stop") is True:
            raise DirectorError("RELEASE_STOP", "Release STOP stays active. Local illustrated preview only.", http_status=409)
        rights = (session.get("plan") or {}).get("rights") or {}
        if rights.get("original_or_cleared") is not True:
            raise DirectorError("RIGHTS_REQUIRED", "Confirm original or rights-cleared fixtures before preview.")
        if not session.get("studio_project_id"):
            raise DirectorError("NOT_READY", "Create the private Studio project before a local preview.")
        from app.core.nova.creative_studio.director_library import recommended_missing

        recommended = recommended_missing(session)
        if session.get("mode") == "professional" and recommended:
            raise DirectorError(
                "MEDIA_REQUIRED",
                "Professional preview needs an imported original still, footage, or authorized audio: "
                + "; ".join(recommended),
                http_status=409,
            )
        session["stage"] = "rendering"
        session["status"] = "in_progress"
        kwargs: dict[str, Any] = {}
        if session.get("category") == "movie":
            kwargs["longform_seconds"] = movie_preview_seconds()
        result = render_category_preview(session, isolated_media_root(), **kwargs)
        owner_id = str(session.get("owner_id") or "")
        session_id = str(session.get("id") or "")
        cancelled = bool(owner_id and session_id and _cancel_flag(owner_id, session_id).is_set())
        if cancelled or session.get("status") == "cancelled":
            session["status"] = "cancelled"
            has_file = any(
                row.get("path") or row.get("name") or row.get("filename")
                for row in session.get("artifacts") or []
            )
            session["next_action"] = "resume_or_export" if has_file else "start_local_preview"
            return {
                "ok": True,
                "message": "Cancelled. Accepted files were kept.",
                "artifacts": session.get("artifacts") or [],
            }
        _merge_file_artifacts(session, result.get("artifacts") or [])
        quality = result.get("quality") or {}
        session["quality_class"] = quality.get("quality_class") or session.get("quality_class") or "draft_placeholder"
        session["stage"] = "review_revise"
        session["next_action"] = "export_deliverable"
        session["status"] = "in_progress"
        return result

    def _apply_full_length_export(
        self,
        owner_id: str,
        session_id: str,
        payload: dict[str, Any],
        *,
        approval_id: str | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        """Long movie encode without holding the session lock so cancel can land."""
        from app.core.nova.creative_studio.director_acceptance import movie_production_seconds, render_category_preview
        from app.core.nova.creative_studio.director_library import recommended_missing
        from app.core.nova.creative_studio.director_media import DirectorMediaError

        req = str(request_id or payload.get("request_id") or "").strip() or new_id("req")
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            if RELEASE_STOP_ACTIVE and payload.get("lift_release_stop") is True:
                raise DirectorError(
                    "RELEASE_STOP",
                    "Release STOP stays active. Local illustrated preview only.",
                    http_status=409,
                )
            if session.get("category") != "movie":
                raise DirectorError("NOT_READY", "Full-length export is only for a movie session.")
            if _cancel_blocks_new_encode(session, owner_id, session_id):
                session["pending_full_length"] = False
                session["updated_at"] = _now()
                self.store.save(session)
                return self.present(session)
            spec = ACTION_REGISTRY.get("export_deliverable")
            if spec is None:
                raise DirectorError("UNKNOWN_ACTION", "That Director action is not in the allowlist.")
            if any(job.get("request_id") == req for job in session.get("jobs") or []):
                return self.present(session)
            if spec["requires_approval"]:
                self._require_fresh_approval(session, approval_id, action="export_deliverable")
            rights = (session.get("plan") or {}).get("rights") or {}
            if rights.get("original_or_cleared") is not True:
                raise DirectorError("RIGHTS_REQUIRED", "Confirm original or rights-cleared fixtures before production export.")
            if not session.get("studio_project_id"):
                raise DirectorError("NOT_READY", "Create the private Studio project before a production export.")
            if not any(row.get("path") or row.get("name") for row in session.get("artifacts") or []):
                raise DirectorError("NOT_READY", "Finish a local movie preview before a full-length export.")
            if str(session.get("stage") or "") not in {"review_revise", "delivered", "rendering"}:
                raise DirectorError("NOT_READY", "Review the local preview before a full-length export.")
            recommended = recommended_missing(session)
            if session.get("mode") == "professional" and recommended:
                raise DirectorError(
                    "MEDIA_REQUIRED",
                    "Professional production export needs an imported original still, footage, or authorized audio: "
                    + "; ".join(recommended),
                    http_status=409,
                )
            if session.get("stage") == "rendering" and session.get("status") == "in_progress":
                return self.present(session)
            if _cancel_blocks_new_encode(session, owner_id, session_id):
                session["pending_full_length"] = False
                session["updated_at"] = _now()
                self.store.save(session)
                return self.present(session)
            session["preview_epoch"] = int(session.get("preview_epoch") or 0) + 1
            session["stage"] = "rendering"
            session["status"] = "in_progress"
            session["pending_full_length"] = True
            session["stage_board"] = _stage_board("rendering")
            session["updated_at"] = _now()
            self.store.save(session)
            working = deepcopy(session)
            kwargs = {"longform_seconds": movie_production_seconds(session)}
        try:
            result = render_category_preview(working, isolated_media_root(), **kwargs)
        except (ProtectedProjectError, DirectorMediaError, DirectorError) as exc:
            with _session_lock(owner_id, session_id):
                session = self._session_or_404(owner_id, session_id)
                if self._preview_is_current(session, working) and session.get("status") == "in_progress":
                    if not self._mark_preview_cancelled(session, owner_id, session_id):
                        self._mark_preview_failed(session, action="export_deliverable")
                    self.store.save(session)
                    self._audit(
                        session,
                        action="export_deliverable",
                        result="error",
                        error_code=getattr(exc, "code", type(exc).__name__),
                        request_id=req,
                    )
            if isinstance(exc, DirectorError):
                raise
            if isinstance(exc, ProtectedProjectError):
                raise DirectorError(exc.code, exc.message, http_status=403) from exc
            raise DirectorError(
                getattr(exc, "code", None) or "ACTION_FAILED",
                getattr(exc, "message", None) or "Production export failed. Retry the safe step.",
                http_status=409,
            ) from exc
        except Exception as exc:
            with _session_lock(owner_id, session_id):
                session = self._session_or_404(owner_id, session_id)
                if self._preview_is_current(session, working) and session.get("status") == "in_progress":
                    if not self._mark_preview_cancelled(session, owner_id, session_id):
                        self._mark_preview_failed(session, action="export_deliverable")
                    self.store.save(session)
                    self._audit(session, action="export_deliverable", result="error", error_code=type(exc).__name__, request_id=req)
            raise DirectorError(
                "ACTION_FAILED",
                f"export_deliverable failed: {type(exc).__name__}. Retry the safe step or skip optional items.",
            ) from exc
        with _session_lock(owner_id, session_id):
            session = self._session_or_404(owner_id, session_id)
            cancelled = self._mark_preview_cancelled(session, owner_id, session_id)
            stale = not self._preview_is_current(session, working)
            paused = session.get("status") == "paused"
            left_render = session.get("stage") != "rendering"
            if cancelled or stale or paused or left_render:
                if cancelled:
                    message = "Cancelled. Accepted files were kept."
                elif paused:
                    message = "Paused. Accepted files were kept."
                else:
                    message = "Production export finished. Your later edits were kept."
                result = {
                    "ok": True,
                    "message": message,
                    "artifacts": session.get("artifacts") or [],
                    "publishing": False,
                    "full_length": False,
                }
            else:
                _merge_file_artifacts(session, result.get("artifacts") or [])
                quality = result.get("quality") or {}
                session["quality_class"] = quality.get("quality_class") or session.get("quality_class")
                session["stage"] = "delivered"
                session["next_action"] = "download"
                session["status"] = "delivered"
                session["pending_full_length"] = False
                result = {
                    "ok": True,
                    "message": (
                        "Private full-length movie export is ready. Preview stayed capped. Nothing was published. "
                        "Illustrated chapters, not photoreal cinema."
                    ),
                    "artifacts": session.get("artifacts") or [],
                    "publishing": False,
                    "full_length": True,
                    "rendered_seconds": result.get("rendered_seconds"),
                }
            session["updated_at"] = _now()
            session["stage_board"] = _stage_board(session["stage"])
            session.setdefault("jobs", []).append(
                {
                    "id": new_id("cjob"),
                    "kind": "export_deliverable",
                    "status": "GENERATED",
                    "request_id": req,
                    "message": result.get("message") or "",
                    "updated_at": _now(),
                }
            )
            self.store.save(session)
            self._audit(session, action="export_deliverable", result="ok", request_id=req, approval_id=approval_id)
            presented = self.present(session)
            presented["action_result"] = result
            return presented

    def _export_deliverable(self, session: dict[str, Any], payload: dict[str, Any] | None = None) -> dict[str, Any]:
        artifacts = [row for row in session.get("artifacts") or [] if row.get("path")]
        if not artifacts:
            raise DirectorError("NOT_READY", "There is no local deliverable to export yet.")
        session["stage"] = "delivered"
        session["next_action"] = "download"
        session["status"] = "delivered"
        _cancel_flag(str(session.get("owner_id") or ""), str(session.get("id") or "")).clear()
        return {
            "ok": True,
            "message": "Private download is ready. Nothing was published or posted.",
            "artifacts": artifacts,
            "publishing": False,
        }

    def _require_fresh_approval(self, session: dict[str, Any], approval_id: str | None, *, action: str) -> None:
        if session.get("mode") == "professional" and action == "start_local_preview":
            # Professional still needs explicit render approval; authorization is unchanged.
            pass
        if not approval_id:
            raise DirectorError("APPROVAL_REQUIRED", "Approve this exact plan version before render or export.", http_status=409)
        match = next((row for row in session.get("approvals") or [] if row.get("id") == approval_id), None)
        if match is None or match.get("valid") is not True:
            raise DirectorError("STALE_APPROVAL", "That approval is not valid. Review the current plan.", http_status=409)
        if match.get("action") != action:
            raise DirectorError("STALE_APPROVAL", "That approval is for a different action.", http_status=409)
        if int(match.get("plan_version") or -1) != int(session.get("plan_version") or 0):
            raise DirectorError("STALE_APPROVAL", "The plan changed after that approval.", http_status=409)

    def _guess_category(self, text: str) -> str | None:
        low = text.lower()
        mapping = (
            ("soundtrack", "original_soundtrack"),
            ("music video", "music_video"),
            ("educational cartoon", "educational_cartoon"),
            ("children", "childrens_story"),
            ("kids story", "childrens_story"),
            ("social", "social_media_video"),
            ("tiktok", "social_media_video"),
            ("instagram reel", "social_media_video"),
            ("commercial", "business_commercial"),
            ("image", "image_production"),
            ("logo", "image_production"),
            ("package", "business_production_package"),
            ("movie", "movie"),
            ("film", "movie"),
        )
        for needle, category in mapping:
            if needle in low:
                return category
        return None

    def _maybe_autorun(self, session: dict[str, Any]) -> None:
        """Automatic mode may run reversible plan steps. Render/export still need approval."""
        if session.get("mode") != "automatic" or not session.get("category"):
            return
        if not session.get("plan"):
            return
        rights = (session.get("plan") or {}).get("rights") or {}
        if rights.get("original_or_cleared") is True:
            return
        ran = False
        if not session.get("studio_project_id"):
            self._create_studio_project(session, {"title": session.get("title") or session["plan"].get("title") or session.get("prompt")})
            ran = True
        if not any(row.get("kind") == "script" for row in session.get("artifacts") or []):
            self._generate_script(session)
            ran = True
        if not any(row.get("kind") == "storyboard" for row in session.get("artifacts") or []):
            self._generate_storyboard(session)
            ran = True
        if not ran:
            return
        session["next_action"] = "acknowledge_rights"
        session["chat"].append(
            {
                "role": "assistant",
                "text": "Automatic mode prepared the private plan, script, and storyboard. Approve rights, then approve local preview. Nothing was published or billed.",
                "at": _now(),
            }
        )

    def _assistant_turn(self, session: dict[str, Any], *, user_text: str, intent: dict[str, Any] | None = None) -> dict[str, Any]:
        text = assistant_reply(session, user_text=user_text, intent=intent or apply_plain_language(session, user_text))
        return {
            "role": "assistant",
            "text": text,
            "at": _now(),
            "user_echo": user_text[:200],
            "live_ai": "BLOCKED",
            "injection": bool(intent and intent.get("blocked") == "injection") or is_injection(user_text),
            "applied": list((intent or {}).get("applied") or []),
        }

    def _audit(self, session: dict[str, Any], *, action: str, result: str, request_id: str | None = None, approval_id: str | None = None, error_code: str | None = None) -> None:
        self.store.append_audit(
            session["owner_id"],
            {
                "at": _now(),
                "owner_id": session["owner_id"],
                "session_id": session["id"],
                "project_id": session.get("studio_project_id"),
                "action": action,
                "approval_id": approval_id,
                "request_id": request_id,
                "result": result,
                "version": session.get("plan_version"),
                "error_code": error_code,
                "mode": session.get("mode"),
                "stage": session.get("stage"),
            },
        )


def seed_beginner_demo(director: CreativeDirector, owner_id: str) -> dict[str, Any]:
    """Private no-billing onboarding example with fictional assets only."""
    session = director.create_session(
        owner_id,
        prompt="Make a 45 second vertical video for Harbor Lamp Co, a fictional lantern shop.",
        category="social_media_video",
        mode="guided",
    )
    raw = director.store.get(owner_id, session["id"])
    assert raw is not None
    raw["beginner_demo"] = True
    raw["title"] = "Harbor Lamp Co — fictional social"
    raw["plan"]["title"] = raw["title"]
    director.store.save(raw)
    return director.present(raw)
