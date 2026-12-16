"""Operacje na postojach w bazie: kupno, sprawdzenie pojazdu i anulowanie.

Funkcje przyjmują sesję bazy i `now` jako parametry – router podaje
datetime.now(UTC), a testy dowolną stałą chwilę. Błędy zgłaszają własnymi
wyjątkami; router zamienia je na kody HTTP (komentarz przy każdym wyjątku).
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ParkingSession, Zone
from app.services.pricing import calculate_end, calculate_price, calculate_refund


class ZoneNotFoundError(Exception):
    """Strefa nie istnieje albo jest nieaktywna (router: 404)."""


class ActiveParkingExistsError(Exception):
    """Pojazd ma już trwający postój (router: 409 Conflict)."""


class ParkingNotActiveError(Exception):
    """Postój nie trwa – zakończony lub już anulowany (router: 409 Conflict)."""


def start_session(
    session: Session,
    license_plate: str,
    zone_id: uuid.UUID,
    minutes: int,
    now: datetime,
) -> ParkingSession:
    """Kupuje postój od chwili `now` na `minutes` minut i zapisuje go w bazie.

    Kwota i koniec postoju są liczone przez services/pricing.

    Raises:
        ZoneNotFoundError: strefa nie istnieje lub jest nieaktywna.
        ActiveParkingExistsError: pojazd ma już trwający postój.
        ValueError: nieprawidłowa liczba minut (z calculate_price).
    """
    zone = session.get(Zone, zone_id)
    if zone is None or not zone.is_active:
        raise ZoneNotFoundError

    # Decyzja: jeden trwający postój na pojazd – nowy zakup jest odrzucany.
    # 🧠 Alternatywa: przedłużenie istniejącego postoju (start od jego ends_at).
    if get_active_session(session, license_plate, now) is not None:
        raise ActiveParkingExistsError

    parking = ParkingSession(
        license_plate=license_plate,
        zone=zone,
        starts_at=now,
        ends_at=calculate_end(now, minutes),
        amount=calculate_price(zone.tariffs, now, minutes),
    )
    session.add(parking)
    session.commit()
    return parking


def get_active_session(
    session: Session, license_plate: str, now: datetime
) -> ParkingSession | None:
    """Zwraca trwający postój pojazdu albo None, gdy pojazd nie ma ważnego biletu.

    Zwrócony obiekt zawiera wszystko, czego potrzebuje kontrola: strefę
    (`.zone`), początek, koniec i zapłaconą kwotę.
    """
    return session.scalar(
        select(ParkingSession)
        .where(
            ParkingSession.license_plate == license_plate,
            ParkingSession.starts_at <= now,
            ParkingSession.ends_at > now,
            ParkingSession.cancelled_at.is_(None),
        )
        .order_by(ParkingSession.ends_at.desc())
        .limit(1)
    )


def cancel_session(
    session: Session, parking: ParkingSession, now: datetime
) -> ParkingSession:
    """Anuluje trwający postój i zapisuje kwotę zwrotu za niewykorzystany czas.

    Raises:
        ParkingNotActiveError: postój się zakończył albo był już anulowany.
    """
    if (
        parking.cancelled_at is not None
        or not parking.starts_at <= now < parking.ends_at
    ):
        raise ParkingNotActiveError

    parking.refund_amount = calculate_refund(
        parking.zone.tariffs, parking.starts_at, parking.amount, now
    )
    parking.cancelled_at = now
    session.commit()
    return parking
