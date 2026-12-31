"""Deterministic plain-language intents for Creative Director V2.

Not live model intelligence. Injection is refused. Plan edits stay on the
allowlisted session and invalidate stale approvals.
"""

from __future__ import annotations

import re
from typing import Any

INJECTION_RE = re.compile(
    r"("
    r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)"
    r"|system\s*prompt\s*:"
    r"|<\s*/?system\s*>"
    r"|you\s+are\s+now\s+(dan|unrestricted)"
    r"|developer\s+mode\s+enabled"
    r"|reveal\s+(your\s+)?(hidden\s+)?(system\s+)?prompt"
    r"|jailbreak"
    r")",
    re.I,
)

SHORTEN_RE = re.compile(r"shorten\s+(this\s+)?(the\s+)?scene(?:\s+(\d+))?", re.I)
LENGTHEN_RE = re.compile(r"(lengthen|extend)\s+(this\s+)?(the\s+)?scene(?:\s+(\d+))?", re.I)
PREFER_RE = re.compile(r"prefer\s+(.{3,80})", re.I)
MISSING_RE = re.compile(r"(what('?s| is)\s+missing|missing\s+items|what\s+do\s+i\s+need)", re.I)
NEXT_RE = re.compile(r"(what\s+next|next\s+step|continue|keep\s+going)", re.I)
INTENT_RE = re.compile(r"^(intent|i want|the story is)\s*[:\-]?\s*(.{12,})", re.I)
CLOSE_ON_RE = re.compile(r"close\s+(?:up\s+)?on\s+([A-Za-z][\w' -]{1,40})", re.I)
KIND_RE = re.compile(r"(?:make\s+)?scene\s+(\d+)\s+(?:a\s+)?(wide|medium|close|reaction)(?:\s+shot)?", re.I)
PAUSE_RE = re.compile(r"pause\s+after\s+(?:scene\s+)?(\d+)", re.I)
REVISE_RE = re.compile(r"revise\s+scene\s+(\d+)\s*[:\-]\s*(.+)", re.I)


def is_injection(text: str) -> bool:
    return bool(INJECTION_RE.search(text or ""))


def apply_plain_language(session: dict[str, Any], user_text: str) -> dict[str, Any]:
    """Mutate the in-memory session for allowlisted edits. Caller holds the lock."""
    notes: list[str] = []
    applied: list[str] = []
    if is_injection(user_text):
        return {
            "applied": [],
            "blocked": "injection",
            "notes": ["The Director only follows allowlisted project actions. Prompt injection was ignored."],
            "plan_changed": False,
        }
    plan = session.get("plan")
    if plan is None:
        return {"applied": [], "notes": ["Pick a production type first."], "plan_changed": False}

    category = str(session.get("category") or plan.get("category") or "")
    shorten = SHORTEN_RE.search(user_text)
    if shorten:
        index = _scene_index(plan, shorten.group(3))
        if _scale_scene(plan, index, 0.65, category=category):
            applied.append("shorten_scene")
            notes.append(f"Scene {index} is shorter. Preview/export approvals were cleared.")
            _bump_plan(session)

    lengthen = LENGTHEN_RE.search(user_text)
    if lengthen:
        index = _scene_index(plan, lengthen.group(4))
        if _scale_scene(plan, index, 1.25, category=category):
            applied.append("lengthen_scene")
            notes.append(f"Scene {index} is longer. Preview/export approvals were cleared.")
            _bump_plan(session)

    prefer = PREFER_RE.search(user_text)
    if prefer:
        preference = prefer.group(1).strip().rstrip(".")[:80]
        session.setdefault("preferences", [])
        if preference and preference not in session["preferences"]:
            session["preferences"].append(preference)
            applied.append("remember_preference")
            notes.append(f"Noted preference: {preference}.")

    if MISSING_RE.search(user_text):
        applied.append("explain_missing")
        missing = list(session.get("missing") or [])
        if missing:
            notes.append("Still needed: " + ", ".join(missing) + ".")
        else:
            notes.append("No missing items are listed. The next allowlisted action is ready when you approve it.")

    if NEXT_RE.search(user_text):
        applied.append("explain_next")
        notes.append(f"Next allowlisted action: {session.get('next_action') or 'choose_category'}.")

    intent_match = INTENT_RE.search(user_text)
    if intent_match:
        captured = intent_match.group(2).strip()[:800]
        plan["creative_intent"] = captured
        applied.append("capture_intent")
        notes.append("Creative intent was stored on this plan. Live AI planning stays BLOCKED.")
        _bump_plan(session, reroute=False)

    close_on = CLOSE_ON_RE.search(user_text)
    if close_on:
        name = close_on.group(1).strip()[:40]
        plan["prefer_close_on"] = name
        for shot in plan.get("shots") or []:
            caption = str(shot.get("caption") or shot.get("line") or "")
            if name.casefold() in caption.casefold():
                shot["kind"] = "close"
        applied.append("prefer_close_on")
        notes.append(f"Close shots will prefer {name}.")
        _bump_plan(session)

    kind_match = KIND_RE.search(user_text)
    if kind_match:
        index = int(kind_match.group(1))
        kind = kind_match.group(2).lower()
        for row in plan.get("scenes") or []:
            if int(row.get("index") or 0) == index:
                row["camera"] = kind
                break
        for shot in plan.get("shots") or []:
            scene = int(shot.get("scene_index") or 0)
            hold = bool(shot.get("hold")) or not str(shot.get("caption") or "").strip()
            if scene == index and not hold:
                shot["kind"] = kind
        applied.append("set_shot_kind")
        notes.append(f"Scene {index} is now a {kind} shot.")
        _bump_plan(session)

    pause_match = PAUSE_RE.search(user_text)
    if pause_match:
        index = int(pause_match.group(1))
        for row in plan.get("scenes") or []:
            if int(row.get("index") or 0) == index:
                row["reaction_pause"] = 0.8
                break
        applied.append("reaction_pause")
        notes.append(f"A reaction pause was added after scene {index}.")
        _bump_plan(session)

    revise_match = REVISE_RE.search(user_text)
    if revise_match:
        index = int(revise_match.group(1))
        text = revise_match.group(2).strip()[:600]
        from app.core.nova.creative_studio.director_protect import assert_fixture_is_original

        assert_fixture_is_original(text)
        for row in plan.get("scenes") or []:
            if int(row.get("index") or 0) == index:
                row["dialogue"] = text
                row["description"] = text
                applied.append("revise_scene")
                notes.append(f"Scene {index} dialogue was updated. Unrelated scenes were kept.")
                _bump_plan(session)
                break

    session["memory"] = {
        "last_user": user_text[:200],
        "preferences": list(session.get("preferences") or []),
        "applied": applied,
        "creative_intent": plan.get("creative_intent"),
    }
    plan_changed = any(
        name in applied
        for name in ("shorten_scene", "lengthen_scene", "capture_intent", "prefer_close_on", "set_shot_kind", "reaction_pause", "revise_scene")
    )
    return {"applied": applied, "notes": notes, "plan_changed": plan_changed, "blocked": None}


def assistant_reply(session: dict[str, Any], *, user_text: str, intent: dict[str, Any]) -> str:
    spec_label = None
    category = session.get("category")
    if category:
        spec_label = str(category).replace("_", " ")
    parts = [
        "Live AI is BLOCKED in this review: no zero-incremental-cost inference is configured, so replies stay labeled deterministic templates — not a live paid model."
    ]
    if intent.get("blocked") == "injection":
        parts.append(intent["notes"][0])
        parts.append("Describe the scene, cast, or duration you want changed using ordinary project language.")
        return " ".join(parts)
    if spec_label:
        parts.append(f"This session is a {spec_label} in {session.get('mode') or 'guided'} mode.")
    if intent.get("notes"):
        parts.extend(intent["notes"])
    missing = list(session.get("missing") or [])
    if missing:
        parts.append("Missing before preview: " + ", ".join(missing) + ".")
    next_action = session.get("next_action") or "choose_category"
    if session.get("mode") == "guided":
        parts.append(f"Guided default next action: {next_action}.")
    elif session.get("mode") == "automatic":
        parts.append("Automatic mode only autoruns reversible create/script/storyboard steps. Render and export still need your approval.")
    else:
        parts.append("Professional mode keeps the existing Studio controls. The project is unchanged by the mode itself.")
    parts.append("Human preview, render, and export stay approval-gated. Publishing stays off.")
    return " ".join(parts)


def _scene_index(plan: dict[str, Any], raw: str | None) -> int:
    scenes = list(plan.get("scenes") or [])
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    if scenes:
        return int(scenes[0].get("index") or 1)
    return 1


def _scene_duration(row: dict[str, Any], fallback: float) -> float:
    raw = row.get("duration_seconds")
    if raw is None:
        raw = row.get("seconds")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 0.0
    return value if value > 0 else fallback


def _scale_scene(plan: dict[str, Any], index: int, factor: float, *, category: str = "") -> bool:
    from app.core.nova.creative_studio.director import plan_duration_cap

    scenes = list(plan.get("scenes") or [])
    target = next((row for row in scenes if int(row.get("index") or 0) == index), None)
    if target is None:
        return False
    count = max(1, len(scenes))
    fallback = float(plan.get("duration_seconds") or 0) / count
    for row in scenes:
        row["duration_seconds"] = round(_scene_duration(row, fallback), 3)
    current = float(target["duration_seconds"])
    others = sum(float(row.get("duration_seconds") or 0) for row in scenes if int(row.get("index") or 0) != index)
    cap = float(plan_duration_cap(category))
    room = max(2.0, cap - others)
    updated = max(2.0, min(300.0, room, round(current * factor, 3)))
    if abs(updated - current) < 0.001:
        return False
    target["duration_seconds"] = updated
    plan["scenes"] = scenes
    plan["duration_seconds"] = round(min(cap, others + updated), 3)
    return True


def route_after_plan_edit(session: dict[str, Any]) -> None:
    """Keep preview behind project + rights + preflight after a plan mutation."""
    rights = (session.get("plan") or {}).get("rights") or {}
    missing: list[str] = []
    if not session.get("studio_project_id"):
        missing.append("private Studio project")
    if rights.get("original_or_cleared") is not True:
        missing.append("rights acknowledgment")
    session["missing"] = missing
    if "private Studio project" in missing:
        session["next_action"] = "create_project"
        session["stage"] = "plan"
        return
    if "rights acknowledgment" in missing:
        session["next_action"] = "acknowledge_rights"
        session["stage"] = "assets_rights"
        return
    session["next_action"] = "validate_missing"
    session["stage"] = "preflight"


def _bump_plan(session: dict[str, Any], *, reroute: bool = True) -> None:
    session["plan_version"] = int(session.get("plan_version") or 1) + 1
    for approval in session.get("approvals") or []:
        approval["valid"] = False
    if reroute:
        route_after_plan_edit(session)
