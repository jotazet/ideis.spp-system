"""Testy operacji na postojach z app/services/parkings.py (baza SQLite w pamięci).

Fixture'y `db` (pusta baza) i `zone_a` (Strefa A z cennikiem) są w tests/conftest.py.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import ParkingSession, Zone
from app.services.parkings import (
    ActiveParkingExistsError,
    ParkingNotActiveError,
    ZoneNotFoundError,
    cancel_session,
    get_active_session,
    start_session,
)

NOW = datetime(2027, 1, 13, 9, 0, tzinfo=UTC)  # środa 10:00 PL
TODO = pytest.mark.skip(reason="Do uzupełnienia")


def add_parking(
    db: Session,
    zone: Zone,
    plate: str = "KR12345",
    starts: datetime = NOW - timedelta(hours=1),
    ends: datetime = NOW + timedelta(hours=1),
    amount: str = "18.00",
) -> ParkingSession:
    """Zapisuje postój bezpośrednio w bazie (domyślnie trwający w chwili NOW)."""
    parking = ParkingSession(
        license_plate=plate,
        zone=zone,
        starts_at=starts,
        ends_at=ends,
        amount=Decimal(amount),
    )
    db.add(parking)
    db.commit()
    return parking


# --- start_session (kupno postoju) ------------------------------------------------


def test_cannot_start_in_unknown_zone(db, zone_a):
    with pytest.raises(ZoneNotFoundError):
        start_session(db, "KR12345", uuid.uuid4(), 60, NOW)


def test_cannot_start_in_inactive_zone(db, zone_a):
    zone_a.is_active = False
    db.commit()

    with pytest.raises(ZoneNotFoundError):
        start_session(db, "KR12345", zone_a.id, 60, NOW)


def test_cannot_start_when_vehicle_has_active_parking(db, zone_a):
    add_parking(db, zone_a)

    with pytest.raises(ActiveParkingExistsError):
        start_session(db, "KR12345", zone_a.id, 60, NOW)


@TODO
def test_start_saves_parking_with_price_and_end(db, zone_a):
    # start_session(db, "KR12345", zone_a.id, 90, NOW) → zapisany postój:
    # starts_at == NOW, ends_at == NOW + 90 min, amount == Decimal("14.00")
    ...


@TODO
def test_started_parking_is_active(db, zone_a):
    # po start_session get_active_session(db, "KR12345", NOW) zwraca ten postój
    ...


@TODO
def test_can_start_again_after_previous_ended(db, zone_a):
    # add_parking zakończony godzinę temu → start_session przechodzi
    ...


@TODO
def test_invalid_minutes_raise(db, zone_a):
    # minutes=0 → ValueError (z calculate_price)
    ...


# --- get_active_session (kontrola) ------------------------------------------------


def test_returns_active_parking_with_details(db, zone_a):
    add_parking(db, zone_a)

    active = get_active_session(db, "KR12345", NOW)

    assert active is not None
    assert active.zone.name == "Strefa A"
    assert active.amount == Decimal("18.00")
    assert active.starts_at < NOW < active.ends_at


def test_no_parking_returns_none(db, zone_a):
    assert get_active_session(db, "KR12345", NOW) is None


def test_finished_parking_is_not_active(db, zone_a):
    add_parking(
        db, zone_a, starts=NOW - timedelta(hours=2), ends=NOW - timedelta(hours=1)
    )

    assert get_active_session(db, "KR12345", NOW) is None


def test_parking_is_not_active_exactly_at_end(db, zone_a):
    add_parking(db, zone_a, ends=NOW)

    assert get_active_session(db, "KR12345", NOW) is None


def test_other_plate_is_not_matched(db, zone_a):
    add_parking(db, zone_a, plate="WA99999")

    assert get_active_session(db, "KR12345", NOW) is None


def test_returns_current_parking_when_vehicle_has_several(db, zone_a):
    add_parking(
        db, zone_a, starts=NOW - timedelta(hours=3), ends=NOW - timedelta(hours=2)
    )
    current = add_parking(db, zone_a)

    assert get_active_session(db, "KR12345", NOW).id == current.id


def test_cancelled_parking_is_not_active(db, zone_a):
    parking = add_parking(db, zone_a)
    parking.cancelled_at = NOW - timedelta(minutes=5)
    parking.refund_amount = Decimal("0.00")
    db.commit()

    assert get_active_session(db, "KR12345", NOW) is None


# --- cancel_session (anulowanie) --------------------------------------------------


def test_cannot_cancel_finished_parking(db, zone_a):
    parking = add_parking(
        db, zone_a, starts=NOW - timedelta(hours=2), ends=NOW - timedelta(hours=1)
    )

    with pytest.raises(ParkingNotActiveError):
        cancel_session(db, parking, NOW)


def test_cannot_cancel_twice(db, zone_a):
    parking = add_parking(db, zone_a)
    parking.cancelled_at = NOW - timedelta(minutes=5)
    parking.refund_amount = Decimal("0.00")
    db.commit()

    with pytest.raises(ParkingNotActiveError):
        cancel_session(db, parking, NOW)


def test_cancel_saves_refund_and_time(db, zone_a):
    # postój 10:00–14:00 PL za 39.00, anulowany po 1 h (zużyte 9.00)
    parking = add_parking(
        db, zone_a, starts=NOW, ends=NOW + timedelta(hours=4), amount="39.00"
    )
    cancelled_at = NOW + timedelta(hours=1)

    cancel_session(db, parking, cancelled_at)

    db.refresh(parking)  # odczyt z bazy – sprawdza, że zmiany zostały zapisane
    assert parking.cancelled_at == cancelled_at
    assert parking.refund_amount == Decimal("30.00")
    assert parking.ends_at == NOW + timedelta(hours=4)  # zakupiony koniec bez zmian


def test_cancelled_parking_allows_new_purchase(db, zone_a):
    parking = add_parking(db, zone_a)
    cancel_session(db, parking, NOW)

    new_parking = start_session(db, "KR12345", zone_a.id, 60, NOW)

    assert get_active_session(db, "KR12345", NOW).id == new_parking.id
