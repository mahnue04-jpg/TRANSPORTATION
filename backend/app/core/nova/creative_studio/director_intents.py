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

    shorten = SHORTEN_RE.search(user_text)
    if shorten:
        index = _scene_index(plan, shorten.group(3))
        if _scale_scene(plan, index, 0.65):
            applied.append("shorten_scene")
            notes.append(f"Scene {index} is shorter. Preview/export approvals were cleared.")
            _bump_plan(session)

    lengthen = LENGTHEN_RE.search(user_text)
    if lengthen:
        index = _scene_index(plan, lengthen.group(4))
        if _scale_scene(plan, index, 1.25):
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

    session["memory"] = {
        "last_user": user_text[:200],
        "preferences": list(session.get("preferences") or []),
        "applied": applied,
    }
    return {"applied": applied, "notes": notes, "plan_changed": "shorten_scene" in applied or "lengthen_scene" in applied, "blocked": None}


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


def _scale_scene(plan: dict[str, Any], index: int, factor: float) -> bool:
    scenes = list(plan.get("scenes") or [])
    target = next((row for row in scenes if int(row.get("index") or 0) == index), None)
    if target is None:
        return False
    current = float(target.get("duration_seconds") or target.get("seconds") or 4.0)
    updated = max(2.0, min(300.0, round(current * factor, 3)))
    target["duration_seconds"] = updated
    target["seconds"] = updated
    plan["scenes"] = scenes
    total = sum(float(row.get("seconds") or 0) for row in scenes)
    if total > 0:
        plan["duration_seconds"] = round(total, 3)
    return True


def _bump_plan(session: dict[str, Any]) -> None:
    session["plan_version"] = int(session.get("plan_version") or 1) + 1
    for approval in session.get("approvals") or []:
        approval["valid"] = False
    session["stage"] = "review_revise"
    session["next_action"] = "start_local_preview"
