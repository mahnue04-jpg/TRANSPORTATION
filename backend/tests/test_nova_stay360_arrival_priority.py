"""Arrival-delay priority, room and stall preview, and fail-closed assignment."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

from stay360_support import (
    CEDAR_TENANT,
    HARBOR_TENANT,
    assert_clean,
    client_for,
    reset_stay360_store,
    user,
)

from app.core.nova.stay360.store import STORE


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.delenv("STAY360_ARRIVAL_PRIORITY", raising=False)
    reset_stay360_store()
    yield
    reset_stay360_store()


def _enable(monkeypatch) -> None:
    monkeypatch.setenv("STAY360_ARRIVAL_PRIORITY", "1")


def test_arrival_priority_flag_defaults_off_and_leaves_prior_contracts(monkeypatch):
    client = client_for(user("staff-harbor", "staff", HARBOR_TENANT))
    meta = client.get("/api/nova/stay360/meta").json()
    assert meta["arrival_priority_enabled"] is False
    assert meta["arrival_priority_flag"] == "STAY360_ARRIVAL_PRIORITY"
    dashboard = client.get("/api/nova/stay360/dashboard").json()
    assert dashboard["arrival_priority_enabled"] is False
    assert dashboard["housekeeping_priority"] == []
    assert dashboard["assignment_previews"] == []
    assert dashboard["counts"]["eligible_check_in"] == 1
    guest = client_for(user("guest-drew", "rider", HARBOR_TENANT))
    checked_in = guest.post("/api/nova/stay360/reservations/STAY-HLI-1008/mobile-check-in", json={})
    assert checked_in.status_code == 200, checked_in.text
    assert checked_in.json()["assignment_preview"] is None
    assert checked_in.json()["payment_captured"] is False
    assert checked_in.json()["door_access"] == "not_issued"
    assert_clean(dashboard)
    assert_clean(checked_in.json())


def test_delay_refresh_reranks_housekeeping_priority(monkeypatch):
    _enable(monkeypatch)
    staff = client_for(user("staff-harbor", "staff", HARBOR_TENANT))
    before = staff.get("/api/nova/stay360/dashboard").json()
    assert before["arrival_priority_enabled"] is True
    ranks = [row["reservation_reference"] for row in before["housekeeping_priority"]]
    assert ranks == ["STAY-HLI-1001", "STAY-HLI-1002"]
    assert before["housekeeping_priority"][0]["priority_reason"] == "arrival_eta"
    assert before["housekeeping_priority"][0]["eta_local"] == "16:10"
    assert before["housekeeping_priority"][0]["room_number"] == "214"
    assert "STAY-HLI-1008" not in ranks
    assert "STAY-HLI-1015" not in ranks
    assert_clean(before)

    refreshed = staff.post("/api/nova/stay360/arrivals/refresh", json={})
    assert refreshed.status_code == 200
    assert refreshed.json()["network_providers"] == "disabled"
    after = staff.get("/api/nova/stay360/dashboard").json()
    delayed = after["housekeeping_priority"]
    assert [row["reservation_reference"] for row in delayed] == ["STAY-HLI-1001", "STAY-HLI-1002"]
    assert delayed[0]["priority_reason"] == "delayed_arrival"
    assert delayed[0]["arrival_status"] == "delayed"
    assert delayed[0]["eta_local"] == "16:50"
    assert delayed[1]["eta_local"] == "17:40"
    assert_clean(after)

    staff.post("/api/nova/stay360/rooms/214/housekeeping", json={"status": "in_progress"})
    staff.post("/api/nova/stay360/rooms/214/housekeeping", json={"status": "inspected"})
    ready = staff.get("/api/nova/stay360/dashboard").json()
    assert [row["reservation_reference"] for row in ready["housekeeping_priority"]] == ["STAY-HLI-1002"]


def test_eligible_check_in_returns_own_room_and_stall_preview(monkeypatch):
    _enable(monkeypatch)
    guest = user("guest-drew", "rider", HARBOR_TENANT)
    client = client_for(guest)
    prearrival = client.get("/api/nova/stay360/prearrival")
    assert prearrival.status_code == 200, prearrival.text
    preview = prearrival.json()["assignment_preview"]
    assert preview["reservation_reference"] == "STAY-HLI-1008"
    assert preview["room_number"] == "118"
    assert preview["room_readiness"] == "ready"
    assert preview["stall_code"] == "P04"
    assert preview["stall_status"] == "occupied"
    assert preview["vehicle_label"] == "Gray coupe"
    assert preview["gate_access"] == "not_issued"
    assert preview["payment_captured"] is False
    assert "Blue sedan" not in prearrival.text
    assert_clean(prearrival.json(), guest.email)

    checked_in = client.post("/api/nova/stay360/reservations/STAY-HLI-1008/mobile-check-in", json={})
    assert checked_in.status_code == 200, checked_in.text
    result = checked_in.json()
    assert result["confirmation_code"] == "SIM-STAY-HLI-1008"
    assert result["assignment_preview"]["stall_code"] == "P04"
    assert result["assignment_preview"]["room_number"] == "118"
    assert result["door_access"] == "not_issued"
    assert result["physical_access_control"] is False
    assert result["payment_captured"] is False
    assert_clean(result, guest.email)

    staff = client_for(user("staff-harbor", "staff", HARBOR_TENANT))
    board = staff.get("/api/nova/stay360/dashboard").json()
    drew = next(row for row in board["assignment_previews"] if row["reservation_reference"] == "STAY-HLI-1008")
    assert drew["stall_code"] == "P04"
    assert board["counts"]["simulated_checked_in"] == 1
    assert_clean(board)


def test_priority_and_preview_stay_inside_the_hotel(monkeypatch):
    _enable(monkeypatch)
    harbor = client_for(user("staff-harbor", "staff", HARBOR_TENANT))
    cedar = client_for(user("staff-cedar", "staff", CEDAR_TENANT))
    guest = client_for(user("guest-avery", "rider", HARBOR_TENANT))
    harbor_board = harbor.get("/api/nova/stay360/dashboard").json()
    cedar_board = cedar.get("/api/nova/stay360/dashboard").json()
    harbor_refs = {row["reservation_reference"] for row in harbor_board["assignment_previews"]}
    cedar_refs = {row["reservation_reference"] for row in cedar_board["assignment_previews"]}
    assert "STAY-CRH-2001" not in harbor_refs
    assert "STAY-HLI-1001" not in cedar_refs
    assert "C. Reed" not in str(harbor_board)
    assert "A. Lane" not in str(cedar_board)
    assert guest.get("/api/nova/stay360/dashboard").status_code == 403
    hidden = harbor.get("/api/nova/stay360/reservations/STAY-CRH-2001")
    assert hidden.status_code == 404
    assert_clean(harbor_board)
    assert_clean(cedar_board)


def test_released_or_ambiguous_stall_fails_closed_when_flag_is_on(monkeypatch):
    _enable(monkeypatch)
    staff = client_for(user("staff-harbor", "staff", HARBOR_TENANT))
    guest = client_for(user("guest-drew", "rider", HARBOR_TENANT))
    staff.post("/api/nova/stay360/parking/P04/status", json={"status": "released"})
    denied = guest.post("/api/nova/stay360/reservations/STAY-HLI-1008/mobile-check-in", json={})
    assert denied.status_code == 409
    assert denied.json()["detail"]["result"]["check_in_blockers"] == ["stall_not_assigned"]
    assert denied.json()["detail"]["result"]["payment_captured"] is False
    assert denied.json()["detail"]["result"]["door_access"] == "not_issued"
    preview = guest.get("/api/nova/stay360/prearrival").json()["assignment_preview"]
    assert preview["stall_assignment"] == "released"
    assert preview["gate_access"] == "not_issued"

    def duplicate(tenants):
        tenants[HARBOR_TENANT]["stalls"]["P99"] = {
            "reservation_reference": "STAY-HLI-1001",
            "vehicle_label": "Blue sedan",
            "status": "assigned",
        }

    STORE.write(duplicate)
    avery = client_for(user("guest-avery", "rider", HARBOR_TENANT))
    ambiguous = avery.get("/api/nova/stay360/prearrival").json()["assignment_preview"]
    assert ambiguous["stall_assignment"] == "ambiguous"
    assert ambiguous["stall_code"] is None
    assert ambiguous["vehicle_label"] is None
    blocked = avery.post("/api/nova/stay360/reservations/STAY-HLI-1001/mobile-check-in", json={})
    assert blocked.status_code == 409
    assert "stall_assignment_unavailable" in blocked.json()["detail"]["result"]["check_in_blockers"]
    assert_clean(blocked.json())


def test_unknown_room_or_stall_state_fails_closed(monkeypatch):
    _enable(monkeypatch)
    staff = client_for(user("staff-harbor", "staff", HARBOR_TENANT))

    def break_room(tenants):
        tenants[HARBOR_TENANT]["rooms"]["214"]["housekeeping_status"] = "unknown"

    STORE.write(break_room)
    dashboard = staff.get("/api/nova/stay360/dashboard")
    assert dashboard.status_code == 409
    assert dashboard.json()["detail"]["code"] == "room_assignment_unavailable"
    assert "A. Lane" not in dashboard.text
    lookup = staff.get("/api/nova/stay360/reservations/STAY-HLI-1001")
    assert lookup.status_code == 409
    foreign = client_for(user("staff-cedar", "staff", CEDAR_TENANT)).get(
        "/api/nova/stay360/reservations/STAY-HLI-1001"
    )
    assert foreign.status_code == 404
    guest = client_for(user("guest-avery", "rider", HARBOR_TENANT))
    prearrival = guest.get("/api/nova/stay360/prearrival")
    assert prearrival.status_code == 409
    assert prearrival.json()["detail"]["code"] == "room_assignment_unavailable"
    assert "Avery Quinn Lane" not in prearrival.text
    before = STORE.read(
        lambda tenants: tenants[HARBOR_TENANT]["reservations"][0]["arrival"]["index"]
    )
    refresh = staff.post("/api/nova/stay360/arrivals/refresh", json={})
    assert refresh.status_code == 409
    assert refresh.json()["detail"]["code"] == "room_assignment_unavailable"
    after = STORE.read(
        lambda tenants: tenants[HARBOR_TENANT]["reservations"][0]["arrival"]["index"]
    )
    assert after == before
    reset_stay360_store()

    def break_stall(tenants):
        tenants[HARBOR_TENANT]["stalls"]["P12"]["status"] = "held"

    STORE.write(break_stall)
    parking = staff.get("/api/nova/stay360/parking")
    assert parking.status_code == 409
    assert parking.json()["detail"]["code"] == "stall_assignment_unavailable"
    changed = staff.post("/api/nova/stay360/parking/P12/status", json={"status": "occupied"})
    assert changed.status_code == 409
    guest = client_for(user("guest-avery", "rider", HARBOR_TENANT))
    preview = guest.get("/api/nova/stay360/prearrival").json()["assignment_preview"]
    assert preview["stall_assignment"] == "unavailable"
    assert preview["stall_code"] is None
    assert_clean(preview)
