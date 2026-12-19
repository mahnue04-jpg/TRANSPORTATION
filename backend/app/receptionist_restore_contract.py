"""Pure contract helpers for AMICOR receptionist restore honesty checks.

No network I/O. Used by the verification script and unit tests so we do not
fabricate a live receptionist from Health ISF main (where Growth Agent /
receptionist mounts are absent) or confuse ``voice_ready`` with live PSTN.
"""

from __future__ import annotations

from typing import Any, Mapping


def classify_health_payload(payload: Mapping[str, Any] | None) -> dict[str, Any]:
    """Classify a slim receptionist readiness body.

    ``voice_ready`` means the dedicated runtime finished mounting voice routes.
    It does **not** mean live Twilio audio / REAL_VOICE is authorized.
    """
    body = dict(payload or {})
    runtime = str(body.get("runtime") or "")
    voice_ready = bool(body.get("voice_ready"))
    commit = str(body.get("commit") or "")
    is_slim_receptionist = runtime in {"receptionist", "receptionist-early"}
    return {
        "runtime": runtime,
        "commit": commit,
        "voice_ready": voice_ready,
        "is_slim_receptionist_runtime": is_slim_receptionist,
        "implies_live_voice": False,
        "live_voice_note": (
            "voice_ready only signals route mount completion on the slim "
            "receptionist process; REAL_VOICE remains hard-off in code unless "
            "an owner-authorized controlled window is separately armed."
        ),
    }


def classify_owner_surface(
    *,
    growth_html_status: int | None,
    static_index_status: int | None,
    auth_login_status: int | None,
    receptionist_status_http: int | None,
    simulator_run_http: int | None,
) -> dict[str, Any]:
    """Decide whether the owner receptionist surface is restored.

    Restored means: owner HTML reachable, static assets reachable, auth login
    mounted, and receptionist APIs present (auth-gated → 401 without token).
    """
    html_ok = growth_html_status == 200
    static_ok = static_index_status == 200
    auth_mounted = auth_login_status in {200, 401, 422, 400}  # not 404
    api_present = receptionist_status_http == 401
    simulator_present = simulator_run_http == 401
    restored = html_ok and static_ok and auth_mounted and api_present
    blockers: list[str] = []
    if not html_ok:
        blockers.append("owner_html_missing")
    if not static_ok:
        blockers.append("static_assets_missing")
    if not auth_mounted:
        blockers.append("auth_login_unmounted")
    if not api_present:
        blockers.append("receptionist_api_absent")
    if not simulator_present:
        blockers.append("voice_simulator_absent")
    return {
        "owner_surface_restored": restored,
        "html_ok": html_ok,
        "static_ok": static_ok,
        "auth_mounted": auth_mounted,
        "receptionist_api_auth_gated": api_present,
        "simulator_auth_gated": simulator_present,
        "blockers": blockers,
    }


def classify_health_isf_main(
    *,
    growth_agent_api_status: int | None,
    growth_page_title_marker: str | None,
) -> dict[str, Any]:
    """Classify Health ISF receptionist exposure without claiming live voice."""
    api_absent = growth_agent_api_status == 404
    api_auth_gated = growth_agent_api_status == 401
    is_platform_shell = bool(
        growth_page_title_marker
        and "Transport. Care. Connect" in growth_page_title_marker
    )
    owner_ui = bool(
        growth_page_title_marker and "Growth Agent" in growth_page_title_marker
    )
    return {
        "growth_agent_receptionist_on_health_isf": api_auth_gated or owner_ui,
        "growth_agent_api_absent": api_absent,
        "growth_agent_api_auth_gated": api_auth_gated,
        "nova_growth_serves_platform_shell": is_platform_shell,
        "nova_growth_serves_owner_ui": owner_ui,
        "implies_live_voice": False,
        "code_only_main_restore_feasible": False,
        "reason": (
            "Production origin/main does not mount the receptionist. A recovered "
            "Health ISF mount stays default-off and is not live telephony."
        ),
    }


def spend_blockers(*, free_postgres_held_by_490: bool = True) -> dict[str, Any]:
    """Document incremental spend for a *new* isolated staging stack."""
    return {
        "reuse_existing_h799_paid_db": {
            "incremental_monthly_usd": 0,
            "note": (
                "nova-receptionist-staging-h799 + nova-receptionist-staging-db-h799 "
                "already exist per draft PR #529. Adopt/Manual Deploy only — do not "
                "re-apply the blueprint (duplicate resources)."
            ),
        },
        "new_isolated_postgres_while_490_holds_free_slot": {
            "incremental_monthly_usd": 6,
            "plan": "0.1c-256mb",
            "blocked_unless_owner_approves": free_postgres_held_by_490,
            "note": (
                "Render allows one free Postgres per workspace. "
                "nova_ga_490_dispos holds that slot."
            ),
        },
        "new_free_web_if_hours_exhausted": {
            "incremental_monthly_usd": 7,
            "plan": "Starter web",
            "blocked_unless_owner_approves": True,
        },
        "agent_must_not_purchase": True,
    }
