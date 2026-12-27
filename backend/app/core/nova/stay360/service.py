"""Stay360 operations: privacy-safe lookup, mock arrivals, readiness, simulated check-in."""

from __future__ import annotations

import re

from .access import Stay360Actor
from .constants import (
    ADMIN_ROLES,
    ADMIN_TRANSITIONS,
    DESCRIPTOR,
    FIXTURE_DATE,
    HOUSEKEEPING_STATUSES,
    PARKING_STATUSES,
    PARKING_TRANSITIONS,
    PRODUCT_NAME,
    STAFF_TRANSITIONS,
    arrival_priority_enabled,
)
from .errors import Stay360Error
from .privacy import PUBLIC_RESERVATION_KEYS, PUBLIC_ROOM_KEYS, project
from .schemas import (
    ArrivalRefreshResult,
    AssignmentPreview,
    CheckInDenied,
    DashboardCounts,
    DashboardResponse,
    GuestPrearrivalResponse,
    HousekeepingPriorityRow,
    HousekeepingResult,
    MobileCheckInResult,
    ParkingAssignment,
    ParkingListResponse,
    ReservationListResponse,
    ReservationView,
    RoomView,
)
from .store import STORE

REFERENCE_RE = re.compile(r"^STAY-[A-Z0-9]+(?:-[A-Z0-9]+)+$")
ROOM_RE = re.compile(r"^[0-9]{3}$")
STALL_RE = re.compile(r"^P[0-9]{2}$")
NOT_FOUND = "That reservation reference was not found for this hotel."


def _readiness(status: str) -> str:
    if status == "out_of_order":
        return "blocked"
    if status == "inspected":
        return "ready"
    if status == "in_progress":
        return "cleaning"
    return "not_ready"


def _room_record(tenant: dict, reservation: dict) -> dict | None:
    room_number = reservation.get("room_number")
    room = tenant["rooms"].get(room_number) if room_number else None
    if room is None or room.get("housekeeping_status") not in HOUSEKEEPING_STATUSES:
        return None
    return room


def _stall_matches(tenant: dict, reference: str) -> list[tuple[str, dict]]:
    return [
        (code, stall)
        for code, stall in tenant["stalls"].items()
        if stall.get("reservation_reference") == reference
    ]


def _assignment_preview(tenant: dict, reservation: dict) -> dict:
    """Describe the assigned room and stall. Unknown or conflicting states fail closed."""
    room = _room_record(tenant, reservation)
    preview = {
        "reservation_reference": reservation["reference"],
        "room_number": reservation["room_number"] if room is not None else None,
        "room_readiness": _readiness(room["housekeeping_status"]) if room is not None else None,
        "room_assignment": "assigned" if room is not None else "unavailable",
        "stall_code": None,
        "stall_status": None,
        "stall_assignment": "unassigned",
        "vehicle_label": None,
        "gate_access": "not_issued",
        "payment_captured": False,
    }
    matches = _stall_matches(tenant, reservation["reference"])
    if len(matches) > 1:
        preview["stall_assignment"] = "ambiguous"
        return preview
    if not matches:
        return preview
    code, stall = matches[0]
    status = stall.get("status")
    label = stall.get("vehicle_label")
    if status not in PARKING_STATUSES or not isinstance(label, str) or any(char.isdigit() for char in label):
        preview["stall_assignment"] = "unavailable"
        return preview
    preview["stall_code"] = code
    preview["stall_status"] = status
    preview["stall_assignment"] = status
    preview["vehicle_label"] = label
    return preview


def _blockers(reservation: dict, room: dict, tenant: dict | None = None) -> list[str]:
    found: list[str] = []
    if reservation["check_in_status"] == "simulated_checked_in":
        found.append("already_checked_in")
    if reservation["arrival_date"] != FIXTURE_DATE:
        found.append("arrival_date_not_today")
    if not reservation["preverified"]:
        found.append("identity_not_preverified")
    if reservation["balance_due"]:
        found.append("balance_review_required")
    housekeeping = room.get("housekeeping_status") if room else None
    if housekeeping not in HOUSEKEEPING_STATUSES:
        found.append("room_assignment_unavailable")
    elif housekeeping == "out_of_order":
        found.append("room_out_of_order")
    elif housekeeping != "inspected":
        found.append("room_not_ready")
    if arrival_priority_enabled() and tenant is not None:
        preview = _assignment_preview(tenant, reservation)
        if preview["room_assignment"] != "assigned" and "room_assignment_unavailable" not in found:
            found.append("room_assignment_unavailable")
        stall_state = preview["stall_assignment"]
        if stall_state in {"unassigned", "released"}:
            found.append("stall_not_assigned")
        elif stall_state in {"ambiguous", "unavailable"}:
            found.append("stall_assignment_unavailable")
    return found


def _priority_rows(tenant: dict) -> list[dict]:
    rows: list[dict] = []
    for reservation in tenant["reservations"]:
        if reservation["arrival_date"] != FIXTURE_DATE:
            continue
        room = _room_record(tenant, reservation)
        if room is None:
            continue
        readiness = _readiness(room["housekeeping_status"])
        if readiness == "ready":
            continue
        step = reservation["arrival"]["steps"][reservation["arrival"]["index"]]
        if readiness == "blocked":
            reason = "room_blocked"
        elif step["status"] == "delayed":
            reason = "delayed_arrival"
        else:
            reason = "arrival_eta"
        guest = tenant["guests"][reservation["guest_user_id"]]
        rows.append(
            {
                "rank": 0,
                "reservation_reference": reservation["reference"],
                "guest_label": guest["guest_label"],
                "room_number": reservation["room_number"],
                "arrival_status": step["status"],
                "eta_local": step["eta_local"],
                "housekeeping_status": room["housekeeping_status"],
                "room_readiness": readiness,
                "priority_reason": reason,
            }
        )

    def sort_key(row: dict) -> tuple:
        blocked = 1 if row["priority_reason"] == "room_blocked" else 0
        delayed = 0 if row["priority_reason"] == "delayed_arrival" else 1
        return (blocked, delayed, row["eta_local"], row["room_number"])

    rows.sort(key=sort_key)
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
    return rows


def _validate_reference(reference: str) -> str:
    cleaned = str(reference or "").strip().upper()
    if not REFERENCE_RE.match(cleaned):
        raise Stay360Error(
            422,
            "invalid_reference",
            "Reservation lookup accepts a reservation reference only.",
        )
    return cleaned


def _require_resolved_rooms(tenant: dict) -> None:
    for reservation in tenant["reservations"]:
        if _room_record(tenant, reservation) is None:
            raise Stay360Error(
                409,
                "room_assignment_unavailable",
                "That room assignment is unavailable.",
            )


def _locate(tenants: dict, reference: str):
    for tenant in tenants.values():
        for reservation in tenant["reservations"]:
            if reservation["reference"] == reference:
                guest = tenant["guests"][reservation["guest_user_id"]]
                room = _room_record(tenant, reservation)
                return tenant, reservation, guest, room
    return None


def _reservation_view(reservation: dict, guest: dict, room: dict, tenant: dict | None = None) -> dict:
    step = reservation["arrival"]["steps"][reservation["arrival"]["index"]]
    blockers = _blockers(reservation, room, tenant)
    raw = {
        "reservation_reference": reservation["reference"],
        "guest_label": guest["guest_label"],
        "room_number": reservation["room_number"],
        "arrival_date": reservation["arrival_date"],
        "departure_date": reservation["departure_date"],
        "arrival_mode": reservation["arrival"]["mode"],
        "arrival_status": step["status"],
        "arrival_detail": step["detail"],
        "eta_local": step["eta_local"],
        "housekeeping_status": room["housekeeping_status"],
        "room_readiness": _readiness(room["housekeeping_status"]),
        "check_in_eligibility": "eligible" if not blockers else "ineligible",
        "check_in_blockers": blockers,
        "check_in_status": reservation["check_in_status"],
    }
    return project(raw, PUBLIC_RESERVATION_KEYS)


def _room_view(tenant: dict, room_number: str) -> dict:
    room = tenant["rooms"][room_number]
    reservation = next(
        item for item in tenant["reservations"] if item["room_number"] == room_number
    )
    guest = tenant["guests"][reservation["guest_user_id"]]
    raw = {
        "room_number": room_number,
        "housekeeping_status": room["housekeeping_status"],
        "room_readiness": _readiness(room["housekeeping_status"]),
        "reservation_reference": reservation["reference"],
        "guest_label": guest["guest_label"],
    }
    return project(raw, PUBLIC_ROOM_KEYS)


def _views(tenant: dict) -> list[dict]:
    _require_resolved_rooms(tenant)
    rows = []
    for reservation in tenant["reservations"]:
        guest = tenant["guests"][reservation["guest_user_id"]]
        room = tenant["rooms"][reservation["room_number"]]
        rows.append(_reservation_view(reservation, guest, room, tenant))
    return rows


def _require_hotel(actor: Stay360Actor) -> None:
    if actor.kind != "hotel":
        raise Stay360Error(
            403,
            "role_not_permitted",
            "This Stay360 action is limited to hotel staff.",
        )


class Stay360Service:
    """Tenant-scoped hotel operations over the in-memory fixture store."""

    provider_calls = 0

    def __init__(self, store=STORE) -> None:
        self.store = store

    def dashboard(self, actor: Stay360Actor) -> DashboardResponse:
        _require_hotel(actor)

        def read(tenants: dict) -> DashboardResponse:
            tenant = tenants[actor.tenant_id]
            arrivals = [ReservationView(**row) for row in _views(tenant)]
            rooms = [
                RoomView(**_room_view(tenant, room_number))
                for room_number in sorted(tenant["rooms"])
            ]
            counts = DashboardCounts(
                reservations=len(arrivals),
                arrivals_today=sum(1 for row in arrivals if row.arrival_date == FIXTURE_DATE),
                rooms_ready=sum(1 for room in rooms if room.room_readiness == "ready"),
                rooms_not_ready=sum(1 for room in rooms if room.room_readiness != "ready"),
                eligible_check_in=sum(1 for row in arrivals if row.check_in_eligibility == "eligible"),
                simulated_checked_in=sum(
                    1 for row in arrivals if row.check_in_status == "simulated_checked_in"
                ),
            )
            enabled = arrival_priority_enabled()
            previews = []
            priority = []
            if enabled:
                priority = [HousekeepingPriorityRow(**row) for row in _priority_rows(tenant)]
                previews = [
                    AssignmentPreview(**_assignment_preview(tenant, reservation))
                    for reservation in tenant["reservations"]
                ]
            return DashboardResponse(
                product_name=PRODUCT_NAME,
                descriptor=DESCRIPTOR,
                tenant_id=actor.tenant_id,
                hotel_name=tenant["hotel_name"],
                fixture_date=FIXTURE_DATE,
                synthetic=True,
                counts=counts,
                arrivals=arrivals,
                rooms=rooms,
                arrival_priority_enabled=enabled,
                housekeeping_priority=priority,
                assignment_previews=previews,
            )

        return self.store.read(read)

    def list_reservations(
        self,
        actor: Stay360Actor,
        reservation_reference: str | None = None,
    ) -> ReservationListResponse:
        _require_hotel(actor)
        reference = _validate_reference(reservation_reference) if reservation_reference else None

        def read(tenants: dict) -> ReservationListResponse:
            rows = [ReservationView(**row) for row in _views(tenants[actor.tenant_id])]
            if reference is not None:
                rows = [row for row in rows if row.reservation_reference == reference]
            return ReservationListResponse(synthetic=True, reservations=rows)

        return self.store.read(read)

    def lookup(self, actor: Stay360Actor, reference: str) -> ReservationView:
        cleaned = _validate_reference(reference)

        def read(tenants: dict) -> ReservationView:
            located = _locate(tenants, cleaned)
            if located is None:
                raise Stay360Error(404, "reservation_not_found", NOT_FOUND)
            tenant, reservation, guest, room = located
            if tenant["tenant_id"] != actor.tenant_id:
                raise Stay360Error(404, "reservation_not_found", NOT_FOUND)
            if actor.kind == "guest" and reservation["guest_user_id"] != actor.user_id:
                raise Stay360Error(404, "reservation_not_found", NOT_FOUND)
            if room is None:
                raise Stay360Error(
                    409,
                    "room_assignment_unavailable",
                    "That room assignment is unavailable.",
                )
            return ReservationView(**_reservation_view(reservation, guest, room, tenant))

        return self.store.read(read)

    def prearrival(self, actor: Stay360Actor) -> GuestPrearrivalResponse:
        if actor.kind != "guest":
            raise Stay360Error(
                403,
                "role_not_permitted",
                "Guest prearrival is limited to the bound guest.",
            )

        def read(tenants: dict) -> GuestPrearrivalResponse:
            tenant = tenants[actor.tenant_id]
            matches = [
                reservation
                for reservation in tenant["reservations"]
                if reservation["guest_user_id"] == actor.user_id
            ]
            if len(matches) != 1:
                raise Stay360Error(
                    404,
                    "guest_reservation_not_found",
                    "No Stay360 reservation is bound to this guest.",
                )
            reservation = matches[0]
            guest = tenant["guests"][reservation["guest_user_id"]]
            room = _room_record(tenant, reservation)
            if room is None:
                raise Stay360Error(
                    409,
                    "room_assignment_unavailable",
                    "That room assignment is unavailable.",
                )
            preview = None
            if arrival_priority_enabled():
                preview = AssignmentPreview(**_assignment_preview(tenant, reservation))
            return GuestPrearrivalResponse(
                product_name=PRODUCT_NAME,
                descriptor=DESCRIPTOR,
                synthetic=True,
                door_access="not_issued",
                physical_access_control=False,
                payment_captured=False,
                reservation=ReservationView(**_reservation_view(reservation, guest, room, tenant)),
                assignment_preview=preview,
            )

        return self.store.read(read)

    def refresh_arrivals(self, actor: Stay360Actor) -> ArrivalRefreshResult:
        """Advance scripted flight and road fixtures one step. No network call is made."""
        _require_hotel(actor)

        def write(tenants: dict) -> ArrivalRefreshResult:
            tenant = tenants[actor.tenant_id]
            _require_resolved_rooms(tenant)
            for reservation in tenant["reservations"]:
                arrival = reservation["arrival"]
                last = len(arrival["steps"]) - 1
                if arrival["index"] < last:
                    arrival["index"] += 1
            rows = [ReservationView(**row) for row in _views(tenant)]
            return ArrivalRefreshResult(
                synthetic=True,
                network_providers="disabled",
                reservations=rows,
            )

        return self.store.write(write)

    def update_housekeeping(
        self,
        actor: Stay360Actor,
        room_number: str,
        status: str,
    ) -> HousekeepingResult:
        _require_hotel(actor)
        cleaned_room = str(room_number or "").strip()
        if not ROOM_RE.match(cleaned_room):
            raise Stay360Error(422, "invalid_room", "Room numbers use three digits.")

        def write(tenants: dict) -> HousekeepingResult:
            tenant = tenants[actor.tenant_id]
            room = tenant["rooms"].get(cleaned_room)
            if room is None:
                raise Stay360Error(404, "room_not_found", "That room was not found for this hotel.")
            current = room["housekeeping_status"]
            transitions = ADMIN_TRANSITIONS if actor.role in ADMIN_ROLES else STAFF_TRANSITIONS
            if current not in transitions:
                raise Stay360Error(
                    409,
                    "room_assignment_unavailable",
                    "That room assignment is unavailable.",
                )
            if status not in transitions[current]:
                if actor.role not in ADMIN_ROLES and (
                    status == "out_of_order" or current == "out_of_order"
                ):
                    raise Stay360Error(
                        403,
                        "admin_required",
                        "Only a hotel admin can change an out-of-order room.",
                    )
                raise Stay360Error(
                    409,
                    "invalid_transition",
                    "That housekeeping transition is not allowed.",
                )
            room["housekeeping_status"] = status
            reservation = next(
                item for item in tenant["reservations"] if item["room_number"] == cleaned_room
            )
            guest = tenant["guests"][reservation["guest_user_id"]]
            return HousekeepingResult(
                room=RoomView(**_room_view(tenant, cleaned_room)),
                reservation=ReservationView(**_reservation_view(reservation, guest, room, tenant)),
            )

        return self.store.write(write)

    def simulate_check_in(self, actor: Stay360Actor, reference: str) -> MobileCheckInResult:
        cleaned = _validate_reference(reference)

        def write(tenants: dict) -> MobileCheckInResult:
            located = _locate(tenants, cleaned)
            if located is None:
                raise Stay360Error(404, "reservation_not_found", NOT_FOUND)
            tenant, reservation, _guest, room = located
            if tenant["tenant_id"] != actor.tenant_id:
                raise Stay360Error(404, "reservation_not_found", NOT_FOUND)
            if actor.kind == "guest" and reservation["guest_user_id"] != actor.user_id:
                raise Stay360Error(404, "reservation_not_found", NOT_FOUND)
            blockers = _blockers(reservation, room or {}, tenant)
            if blockers:
                denied = CheckInDenied(
                    reservation_reference=cleaned,
                    outcome="not_eligible",
                    check_in_blockers=blockers,
                    door_access="not_issued",
                    physical_access_control=False,
                    payment_captured=False,
                )
                raise Stay360Error(
                    409,
                    "not_eligible",
                    "Mobile check-in is not eligible yet.",
                    denied.model_dump(),
                )
            reservation["check_in_status"] = "simulated_checked_in"
            preview = None
            if arrival_priority_enabled():
                preview = AssignmentPreview(**_assignment_preview(tenant, reservation))
            return MobileCheckInResult(
                reservation_reference=cleaned,
                outcome="simulated",
                check_in_status="simulated_checked_in",
                room_number=reservation["room_number"],
                door_access="not_issued",
                physical_access_control=False,
                payment_captured=False,
                confirmation_code=f"SIM-{cleaned}",
                assignment_preview=preview,
            )

        return self.store.write(write)

    def list_parking(self, actor: Stay360Actor) -> ParkingListResponse:
        def read(tenants: dict) -> ParkingListResponse:
            tenant = tenants[actor.tenant_id]
            for stall in tenant["stalls"].values():
                if stall.get("status") not in PARKING_STATUSES:
                    raise Stay360Error(
                        409,
                        "stall_assignment_unavailable",
                        "That stall assignment is unavailable.",
                    )
            stalls = [_parking_view(tenant, code, stall) for code, stall in sorted(tenant["stalls"].items())]
            if actor.kind == "guest":
                stalls = [row for row in stalls if _guest_owns(tenant, actor.user_id, row.reservation_reference)]
            return ParkingListResponse(
                synthetic=True,
                gate_access="not_issued",
                payment_captured=False,
                stalls=stalls,
            )

        return self.store.read(read)

    def update_parking(self, actor: Stay360Actor, stall_code: str, status: str) -> ParkingAssignment:
        _require_hotel(actor)
        cleaned = str(stall_code or "").strip().upper()
        if not STALL_RE.match(cleaned):
            raise Stay360Error(422, "invalid_stall", "Stall codes use the synthetic P-code pattern.")

        def write(tenants: dict) -> ParkingAssignment:
            tenant = tenants[actor.tenant_id]
            stall = tenant["stalls"].get(cleaned)
            if stall is None:
                raise Stay360Error(404, "stall_not_found", "That stall was not found for this hotel.")
            current = stall["status"]
            if current not in PARKING_TRANSITIONS:
                raise Stay360Error(
                    409,
                    "stall_assignment_unavailable",
                    "That stall assignment is unavailable.",
                )
            if status not in PARKING_TRANSITIONS[current]:
                raise Stay360Error(
                    409,
                    "invalid_parking_transition",
                    "That stall status change is not allowed.",
                )
            stall["status"] = status
            return _parking_view(tenant, cleaned, stall)

        return self.store.write(write)


def _guest_owns(tenant: dict, user_id: str, reference: str) -> bool:
    for reservation in tenant["reservations"]:
        if reservation["reference"] == reference:
            return reservation["guest_user_id"] == user_id
    return False


def _parking_view(tenant: dict, code: str, stall: dict) -> ParkingAssignment:
    reservation = next(
        row for row in tenant["reservations"] if row["reference"] == stall["reservation_reference"]
    )
    guest = tenant["guests"][reservation["guest_user_id"]]
    return ParkingAssignment(
        stall_code=code,
        reservation_reference=reservation["reference"],
        guest_label=guest["guest_label"],
        vehicle_label=stall["vehicle_label"],
        status=stall["status"],
        gate_access="not_issued",
        payment_captured=False,
    )


def get_service() -> Stay360Service:
    return Stay360Service(STORE)
