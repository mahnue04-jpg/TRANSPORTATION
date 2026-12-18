"""Enterprise agent board — unified read model for all AMICOR agents.

Builds contract-compliant rows without fabricating activity or revenue.
Unwired agents (operations, receptionist, communications) appear as honest
``disconnected`` / prepare-only rows so one missing agent never blanks the board.
Casting nests under Creative Studio (no duplicate agent channel).
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

from app.core.nova.v3.enterprise_agent_report_contract import (
    AGENT_IDS,
    build_agent_report,
    normalize_legacy_ops_report,
    validate_agent_report,
)
from app.core.nova.v3.enterprise_probe_classify import isolate_agent_board_row

_DEFAULT_ORG = "AMICOR-DEFAULT"
# Heartbeats older than this are marked stale (owner UI must not look "live").
_STALE_AFTER = timedelta(hours=6)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _board_persist_path() -> Path:
    configured = (os.environ.get("NOVA_ENTERPRISE_AGENT_BOARD_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_enterprise_agent_board.json")
    return Path(tempfile.gettempdir()) / "nova_enterprise_agent_board.json"


def _read_disk_overrides() -> dict[str, Any]:
    path = _board_persist_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def persist_agent_heartbeat(
    agent_id: str,
    *,
    organization_id: str = _DEFAULT_ORG,
    payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Durable heartbeat for any agent_id in AGENT_IDS (no fabricated revenue)."""
    if agent_id not in AGENT_IDS:
        raise ValueError(f"unknown agent_id: {agent_id!r}")
    path = _board_persist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    records = _read_disk_overrides()
    agents = records.get("agents") if isinstance(records.get("agents"), dict) else {}
    body = dict(payload or {})
    # Strip secret-looking keys
    body = {
        k: v
        for k, v in body.items()
        if not any(
            tok in str(k).lower()
            for tok in ("token", "secret", "password", "authorization", "api_key")
        )
    }
    agents[agent_id] = {
        "organization_id": organization_id,
        "received_at": _utcnow(),
        "payload": body,
    }
    records = {
        "updated_at": _utcnow(),
        "organization_id": organization_id,
        "agents": agents,
    }
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(records, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
    return agents[agent_id]


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def heartbeat_is_stale(received_at: str | None, *, now: datetime | None = None) -> bool:
    stamp = _parse_iso(received_at)
    if stamp is None:
        return True
    clock = now or datetime.now(timezone.utc)
    return clock - stamp > _STALE_AFTER


def refresh_prepare_only_agent_heartbeats(
    *,
    organization_id: str = _DEFAULT_ORG,
    db: Any | None = None,
) -> dict[str, Any]:
    """Write honest prepare-only heartbeats for Ops / Receptionist / Communications.

    Never invents customers, outreach, or revenue. Uses existing local modules when
    importable; otherwise records an explicit reporting_gap heartbeat so the board
    stays populated after process restart without ChatGPT.
    """
    org = str(organization_id or _DEFAULT_ORG).strip() or _DEFAULT_ORG
    results: dict[str, Any] = {}

    # Operations — surface presence only
    ops_payload: dict[str, Any] = {
        "schedule_status": "prepare_only_local_heartbeat",
        "independent_push": False,
        "prepare_only": True,
        "module": "operations_orchestration_service",
    }
    try:
        import app.core.nova.operations_orchestration_service as ops_mod  # noqa: F401

        ops_payload["module_importable"] = True
    except Exception:
        ops_payload["module_importable"] = False
        ops_payload["reporting_gap"] = True
    results["operations"] = persist_agent_heartbeat(
        "operations", organization_id=org, payload=ops_payload
    )

    # Receptionist — restore contract / pilot surface if present
    recv_payload: dict[str, Any] = {
        "schedule_status": "prepare_only_local_heartbeat",
        "independent_push": False,
        "prepare_only": True,
    }
    try:
        import app.receptionist_restore_contract as recv_mod  # noqa: F401

        recv_payload["module_importable"] = True
        recv_payload["module"] = "receptionist_restore_contract"
    except Exception:
        try:
            import app.core.nova.growth_agent  # noqa: F401

            recv_payload["module_importable"] = True
            recv_payload["module"] = "growth_agent"
        except Exception:
            recv_payload["module_importable"] = False
            recv_payload["reporting_gap"] = True
    results["receptionist"] = persist_agent_heartbeat(
        "receptionist", organization_id=org, payload=recv_payload
    )

    # Communications — counts only, never message bodies
    comms_payload: dict[str, Any] = {
        "schedule_status": "prepare_only_local_heartbeat",
        "independent_push": False,
        "prepare_only": True,
        "module": "communications",
    }
    if db is not None:
        try:
            from app.core.nova.communications import service as comms_service

            # Prefer a lightweight dashboard snapshot when available.
            dash = None
            if hasattr(comms_service, "dashboard"):
                try:
                    dash = comms_service.dashboard(db, organization_id=org, user=None)
                except Exception:
                    dash = None
            if isinstance(dash, dict):
                for key in ("draft_count", "message_count", "event_count", "unread_count"):
                    if key in dash and isinstance(dash[key], int):
                        comms_payload[key] = dash[key]
                comms_payload["counts_only"] = True
            elif dash is not None and hasattr(dash, "model_dump"):
                dumped = dash.model_dump()
                for key in ("draft_count", "message_count", "event_count", "unread_count"):
                    if key in dumped and isinstance(dumped[key], int):
                        comms_payload[key] = dumped[key]
                comms_payload["counts_only"] = True
            else:
                comms_payload["module_importable"] = True
        except Exception:
            comms_payload["reporting_gap"] = True
    else:
        try:
            import app.core.nova.communications  # noqa: F401

            comms_payload["module_importable"] = True
        except Exception:
            comms_payload["reporting_gap"] = True
    results["communications"] = persist_agent_heartbeat(
        "communications", organization_id=org, payload=comms_payload
    )

    return results


def _unwired_prepare_only(
    agent_id: str,
    *,
    organization_id: str,
    deployment_version: str | None,
    note: str,
) -> dict[str, Any]:
    return build_agent_report(
        agent_id=agent_id,
        organization_id=organization_id,
        deployment_version=deployment_version or "unknown",
        scheduled_execution={"status": "not_configured", "independent_push": False},
        assignments={"completed": 0, "pending": 0, "items": []},
        customer_activity={"count": 0, "items": [], "note": note},
        opportunity_activity={"count": 0, "items": []},
        errors=[{"code": "enterprise_reporter_missing", "message": note}],
        owner_restrictions={
            "no_live_charges": True,
            "no_unauthorized_outreach": True,
            "no_fabricated_activity": True,
            "prepare_only": True,
            "chatgpt_required": False,
            "independent_enterprise_push": False,
        },
        connection_flags={
            "evidence_destination_resolved": False,
            "hq_signed_publish_ok": None,
            "live_dashboard_session_verified": False,
            "dashboard_connected_flag": False,
        },
        connection_state="disconnected",
        source=f"nova_{agent_id}_board_honest_gap",
        extras={"reporting_gap": True, "matrix_note": note},
    )


def _row_from_disk_override(
    agent_id: str,
    *,
    organization_id: str,
    deployment_version: str | None,
    override: Mapping[str, Any],
) -> dict[str, Any]:
    payload = override.get("payload") if isinstance(override.get("payload"), dict) else {}
    received_at = str(override.get("received_at") or "") or None
    stale = heartbeat_is_stale(received_at)
    state = "stale" if stale else "unverified"
    return build_agent_report(
        agent_id=agent_id,
        organization_id=str(override.get("organization_id") or organization_id),
        deployment_version=deployment_version
        or str(payload.get("deployment_version") or "unknown"),
        last_successful_heartbeat=received_at,
        last_successful_report=received_at,
        scheduled_execution={
            "status": str(payload.get("schedule_status") or "heartbeat_only"),
            "independent_push": bool(payload.get("independent_push")),
            "stale": stale,
        },
        owner_restrictions={
            "no_live_charges": True,
            "no_unauthorized_outreach": True,
            "no_fabricated_activity": True,
            "prepare_only": True,
        },
        connection_flags={
            "evidence_destination_resolved": True,
            "hq_signed_publish_ok": None,
            "live_dashboard_session_verified": False,
            "dashboard_connected_flag": False,
        },
        connection_state=state,
        source=f"nova_{agent_id}_board_heartbeat",
        extras={
            "heartbeat_payload_keys": sorted(str(k) for k in payload.keys())[:24],
            "stale": stale,
        },
    )


def build_enterprise_agent_board(
    *,
    organization_id: str = _DEFAULT_ORG,
    deployment_version: str | None = None,
    growth_ops: Mapping[str, Any] | None = None,
    creative_ops: Mapping[str, Any] | None = None,
    work_revenue_flags: Mapping[str, Any] | None = None,
    work_revenue_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the seven-agent board. Soft-isolates missing/failed agents."""
    org = str(organization_id or _DEFAULT_ORG).strip() or _DEFAULT_ORG
    deploy = str(deployment_version or os.environ.get("NOVA_GA_EXPECTED_GIT_COMMIT") or "").strip()
    disk = _read_disk_overrides()
    disk_agents = disk.get("agents") if isinstance(disk.get("agents"), dict) else {}

    agents: list[dict[str, Any]] = []

    # Growth
    if growth_ops:
        agents.append(
            normalize_legacy_ops_report(
                agent_id="growth",
                organization_id=org,
                legacy=growth_ops,
                deployment_version=deploy or None,
            )
        )
    elif "growth" in disk_agents:
        agents.append(
            _row_from_disk_override(
                "growth",
                organization_id=org,
                deployment_version=deploy or None,
                override=disk_agents["growth"],
            )
        )
    else:
        agents.append(
            _unwired_prepare_only(
                "growth",
                organization_id=org,
                deployment_version=deploy or None,
                note="Growth ops disk/S2S not visible on this host tip; preserve existing bidirectional path on Health ISF.",
            )
        )

    # Work & Revenue
    wr_flags = dict(work_revenue_flags or {})
    wr_meta = dict(work_revenue_meta or {})
    if wr_flags or wr_meta:
        agents.append(
            build_agent_report(
                agent_id="work_revenue",
                organization_id=org,
                deployment_version=deploy
                or str(wr_meta.get("deployed_git_commit") or "unknown"),
                last_successful_report=str(wr_meta.get("last_accepted_at") or "") or None,
                last_successful_heartbeat=str(wr_meta.get("emitted_at") or "") or None,
                scheduled_execution={
                    "status": str(wr_meta.get("cycle_status") or "unknown"),
                    "independent_push": True,
                    "cron_id": "crn-dca5uqek1f9s738t13p0",
                },
                connection_flags=wr_flags
                or {
                    "evidence_destination_resolved": False,
                    "hq_signed_publish_ok": None,
                    "live_dashboard_session_verified": False,
                    "dashboard_connected_flag": False,
                },
                owner_restrictions={
                    "no_live_charges": True,
                    "no_unauthorized_outreach": True,
                    "no_fabricated_activity": True,
                    "external_submission": False,
                },
                source="nova_work_revenue_board",
            )
        )
    elif "work_revenue" in disk_agents:
        agents.append(
            _row_from_disk_override(
                "work_revenue",
                organization_id=org,
                deployment_version=deploy or None,
                override=disk_agents["work_revenue"],
            )
        )
    else:
        agents.append(
            _unwired_prepare_only(
                "work_revenue",
                organization_id=org,
                deployment_version=deploy or None,
                note="WR hosted evidence flags not supplied to board builder this call.",
            )
        )

    # Creative (+ nested casting note)
    if creative_ops:
        creative = normalize_legacy_ops_report(
            agent_id="creative_studio",
            organization_id=org,
            legacy=creative_ops,
            deployment_version=deploy or None,
        )
        creative.setdefault("extensions", {})
        creative["extensions"]["casting_auditions"] = {
            "nested_under": "creative_studio",
            "independent_hq_channel": False,
            "note": "Casting reports via Creative ops snapshot — no duplicate agent.",
        }
        agents.append(creative)
    elif "creative_studio" in disk_agents:
        agents.append(
            _row_from_disk_override(
                "creative_studio",
                organization_id=org,
                deployment_version=deploy or None,
                override=disk_agents["creative_studio"],
            )
        )
    else:
        agents.append(
            _unwired_prepare_only(
                "creative_studio",
                organization_id=org,
                deployment_version=deploy or None,
                note="Creative ops disk not visible on this host; owner GET routes exist on Health ISF main tip.",
            )
        )

    # Casting — nested marker only (still listed for matrix completeness)
    agents.append(
        build_agent_report(
            agent_id="casting_auditions",
            organization_id=org,
            deployment_version=deploy or "unknown",
            scheduled_execution={
                "status": "nested_under_creative_studio",
                "independent_push": False,
            },
            owner_restrictions={
                "no_live_charges": True,
                "no_unauthorized_outreach": True,
                "no_fabricated_activity": True,
                "prepare_only": True,
                "nested_under": "creative_studio",
            },
            connection_flags={
                "evidence_destination_resolved": bool(creative_ops),
                "hq_signed_publish_ok": None,
                "live_dashboard_session_verified": False,
                "dashboard_connected_flag": False,
            },
            connection_state="unverified" if creative_ops else "disconnected",
            source="nova_casting_nested_board",
            extras={"duplicate_channel_forbidden": True},
        )
    )

    for aid, note in (
        (
            "operations",
            "No Enterprise HQ reporter yet — prepare-only board row; do not invent ops activity.",
        ),
        (
            "receptionist",
            "Receptionist surface restore separate from HQ reporter; board shows disconnected until disk heartbeat.",
        ),
        (
            "communications",
            "Communications product APIs exist; no HQ ops-report push — honest disconnected row.",
        ),
    ):
        if aid in disk_agents:
            agents.append(
                _row_from_disk_override(
                    aid,
                    organization_id=org,
                    deployment_version=deploy or None,
                    override=disk_agents[aid],
                )
            )
        else:
            agents.append(
                _unwired_prepare_only(
                    aid,
                    organization_id=org,
                    deployment_version=deploy or None,
                    note=note,
                )
            )

    rows = []
    for report in agents:
        errs = validate_agent_report(report)
        isolation = isolate_agent_board_row(
            agent_id=str(report.get("agent_id")),
            http_class=None,
            treat_as_sender_failure=False,
        )
        rows.append(
            {
                "report": report,
                "validation_errors": errs,
                "isolation": isolation,
            }
        )

    return {
        "board_ok": True,  # missing agents soft-isolated — never disable whole board
        "contract_version": "enterprise_agent_report_v1",
        "organization_id": org,
        "generated_at": _utcnow(),
        "agent_count": len(rows),
        "agents": rows,
        "hosting_limits": {
            "no_new_paid_services": True,
            "persistence": "disk_json_when_writable",
            "notes": "Render free/starter disk may be ephemeral; prefer /data/onboarding_docs when mounted.",
        },
    }
