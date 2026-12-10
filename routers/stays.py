import json
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from money_utils import add_rupee_fields

router = APIRouter(prefix="/api/bookings", tags=["Check-in / Check-out"])

DATA_DIR = Path(__file__).resolve().parent.parent
ROOMS_FILE = DATA_DIR / "rooms.json"
RESERVATIONS_FILE = DATA_DIR / "reservations.json"


class StayAction(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=32)


def read_json(path: Path):
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail=f"{path.name} is missing or invalid")


def write_json(path: Path, data):
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)


def find_room(room_groups, room_id):
    for group in room_groups:
        for room in group.get("room", []):
            if room.get("room_id") == room_id:
                return room
    return None


def get_reservation_status(reservation):
    """Read either status field and reject conflicting saved values."""
    statuses = {
        str(reservation[key]).strip().lower().replace("_", "").replace("-", "").replace(" ", "")
        for key in ("status", "reservation_status")
        if reservation.get(key) is not None and str(reservation[key]).strip()
    }
    if len(statuses) > 1:
        raise HTTPException(
            status_code=409,
            detail="Reservation status fields conflict; reconcile the saved record first",
        )
    return next(iter(statuses), "")


def authorize_staff(x_role: str):
    if x_role.strip().lower() not in {"admin", "manager", "service"}:
        raise HTTPException(
            status_code=403,
            detail="Only admin, manager, or service staff can perform this action",
        )


@router.post("/{reservation_id}/check-in")
def check_in(
    reservation_id: str,
    action: StayAction,
    x_role: str = Header(..., alias="X-Role"),
):
    authorize_staff(x_role)
    reservations = read_json(RESERVATIONS_FILE)
    room_groups = read_json(ROOMS_FILE)

    reservation = next(
        (item for item in reservations
         if str(item.get("reservation_id", item.get("id"))) == reservation_id),
        None,
    )
    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found")

    if str(reservation.get("user_id")) != action.user_id:
        raise HTTPException(status_code=403, detail="This reservation belongs to another user")

    status = get_reservation_status(reservation)
    if status == "checkedin":
        raise HTTPException(status_code=409, detail="Guest is already checked in")
    if status == "checkedout":
        raise HTTPException(status_code=409, detail="This reservation has already been checked out")
    if status not in {"prebooked", "confirmed", "paid"}:
        raise HTTPException(status_code=409, detail="Reservation is not eligible for check-in")

    # Do not allow a guest to check in before the booked arrival date or
    # on/after the booked departure date.
    try:
        booked_check_in = date.fromisoformat(reservation["check_in"])
        booked_check_out = date.fromisoformat(reservation["check_out"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=409, detail="Reservation has invalid stay dates")

    today = date.today()
    if today < booked_check_in:
        raise HTTPException(status_code=409, detail="Check-in is not available before the booked check-in date")
    if today >= booked_check_out:
        raise HTTPException(status_code=409, detail="The booked check-out date has passed")

    room = find_room(room_groups, reservation.get("room_id"))
    if room is None:
        raise HTTPException(status_code=404, detail="Room assigned to this reservation was not found")
    if room.get("status") != "empty" or room.get("clean") is not True:
        raise HTTPException(status_code=409, detail="Room is not clean and available for check-in")

    now = datetime.now(timezone.utc).isoformat()
    room["status"] = "occupied"
    room["checkin_time"] = now
    reservation["status"] = "checked_in"
    reservation["reservation_status"] = "checked_in"
    reservation["actual_check_in"] = now

    write_json(ROOMS_FILE, room_groups)
    write_json(RESERVATIONS_FILE, reservations)

    return {
        "message": "Check-in successful",
        "reservation_id": reservation_id,
        "room_id": reservation["room_id"],
        "status": reservation["status"],
        "checkin_time": now,
    }


@router.post("/{reservation_id}/check-out")
def check_out(
    reservation_id: str,
    action: StayAction,
    x_role: str = Header(..., alias="X-Role"),
):
    authorize_staff(x_role)
    reservations = read_json(RESERVATIONS_FILE)
    room_groups = read_json(ROOMS_FILE)

    reservation = next(
        (item for item in reservations
         if str(item.get("reservation_id", item.get("id"))) == reservation_id),
        None,
    )
    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found")

    if str(reservation.get("user_id")) != action.user_id:
        raise HTTPException(status_code=403, detail="This reservation belongs to another user")
    if get_reservation_status(reservation) != "checkedin":
        raise HTTPException(status_code=409, detail="Guest must be checked in before check-out")

    room = find_room(room_groups, reservation.get("room_id"))
    if room is None:
        raise HTTPException(status_code=404, detail="Room assigned to this reservation was not found")
    if room.get("status") != "occupied":
        raise HTTPException(status_code=409, detail="Room is not marked as occupied")

    now = datetime.now(timezone.utc).isoformat()
    room["status"] = "cleaning"
    room["clean"] = False
    room["checkout_time"] = now
    reservation["status"] = "checked_out"
    reservation["reservation_status"] = "checked_out"
    reservation["actual_check_out"] = now

    write_json(ROOMS_FILE, room_groups)
    write_json(RESERVATIONS_FILE, reservations)

    return {
        "message": "Check-out successful. Room is now awaiting housekeeping.",
        "reservation_id": reservation_id,
        "room_id": reservation["room_id"],
        "status": reservation["status"],
        "checkout_time": now,
        "room_status": room["status"],
    }


# Payment recording is explicit: checking in/out never proves money was received.
# These endpoints use the same authenticated Admin account as revenue.py.
import os
import tempfile
from typing import Literal
from fastapi import Depends
from revenue import calculate_revenue
from services import authenticate, store_lock


class PaymentTotals(BaseModel):
    room_paid_paise: int = Field(..., strict=True, ge=0)
    service_paid_paise: int = Field(..., strict=True, ge=0)
    confirmed: Literal[True]


def payment_admin(actor=Depends(authenticate)):
    if actor.get("role") != "Admin":
        raise HTTPException(403, "Only Admin can confirm payments")
    return actor


def payment_records(path, optional=False):
    if optional and not path.exists():
        return []
    rows = read_json(path)
    # read_json in the original stay router accepts a non-list as empty.
    # Payment updates require a validated list, so recheck the stored shape.
    with path.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, list) or any(not isinstance(row, dict) for row in raw):
        raise HTTPException(503, f"Invalid records in {path.name}")
    return rows


def payment_reservation(rows, reservation_id):
    matches = [r for r in rows
               if str(r.get("reservation_id", r.get("id"))) == reservation_id]
    if not matches:
        raise HTTPException(404, "Reservation not found")
    if len(matches) != 1:
        raise HTTPException(409, "Duplicate reservation IDs; repair data first")
    return matches[0]


def payment_bill(reservation):
    rid = str(reservation.get("reservation_id", reservation.get("id")))
    services = payment_records(DATA_DIR / "services.json", optional=True)
    linked = [s for s in services if str(s.get("reservation_id")) == rid]
    report = calculate_revenue([reservation], linked)
    if report["excluded_reservations"]:
        raise HTTPException(409, report["excluded_reservations"][0]["problems"])
    return report["included_reservations"][0]


def save_payment_records(rows):
    # Replace this one file atomically; do not partially overwrite its JSON.
    filename = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=RESERVATIONS_FILE.parent,
                                         delete=False) as handle:
            filename = handle.name
            json.dump(rows, handle, indent=4)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(filename, RESERVATIONS_FILE)
    finally:
        if filename and os.path.exists(filename):
            os.unlink(filename)


@router.get("/{reservation_id}/bill", tags=["Payments"])
def get_bill(reservation_id: str, actor=Depends(payment_admin)):
    with store_lock:
        rows = payment_records(RESERVATIONS_FILE)
        return add_rupee_fields(
    payment_bill(payment_reservation(rows, reservation_id))
)


@router.put("/{reservation_id}/payments", tags=["Payments"])
def record_payment_totals(reservation_id: str, body: PaymentTotals,
                          actor=Depends(payment_admin)):
    """Confirm cumulative amounts RECEIVED, including all earlier advances.

    Repeating the same totals does not add the payment twice. This records
    staff-confirmed receipts; it does not charge a card or move any money.
    """
    with store_lock:
        rows = payment_records(RESERVATIONS_FILE)
        reservation = payment_reservation(rows, reservation_id)
        bill = payment_bill(reservation)
        old_room = bill["room_collected_paise"]
        if old_room is None:
            old_room = bill["recorded_advance_paise"] or 0
        old_service = bill["service_collected_paise"] or 0
        if body.room_paid_paise < old_room or body.service_paid_paise < old_service:
            raise HTTPException(409, "Totals cannot decrease below recorded payments/advance; refunds require a separate correction workflow")
        if body.room_paid_paise > bill["room_total_paise"]:
            raise HTTPException(409, "Room payment exceeds room charges")
        if body.service_paid_paise > bill["completed_service_charges_paise"]:
            raise HTTPException(409, "Service payment exceeds completed service charges")
        changed = (reservation.get("room_paid_paise") != body.room_paid_paise
                   or reservation.get("service_paid_paise") != body.service_paid_paise)
        if changed:
            reservation["room_total_paise"] = bill["room_total_paise"]
            reservation["room_paid_paise"] = body.room_paid_paise
            reservation["service_paid_paise"] = body.service_paid_paise
            reservation.setdefault("payment_confirmations", []).append({
                "room_paid_paise": body.room_paid_paise,
                "service_paid_paise": body.service_paid_paise,
                "confirmed_at": datetime.now(timezone.utc).isoformat(),
                "confirmed_by": actor.get("username", actor["role"]),
            })
            save_payment_records(rows)
        return add_rupee_fields({
            "message": (
                "Payment totals recorded"
                if changed
                else "Payment totals already recorded"
            ),
            **payment_bill(reservation),
        })
