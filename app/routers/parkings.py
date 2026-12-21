"""Endpointy postojów: kupno, kontrola pojazdu i anulowanie.

Router tylko tłumaczy HTTP ↔ usługi: logika jest w app/services/parkings.py,
a wyjątki usług zamieniamy tu na kody HTTP (404, 409).
"""

import logging

from fastapi import APIRouter, HTTPException, status

from app.dependencies import NowDep, SessionDep
from app.models import ParkingSession
from app.schemas import ParkingCreate, ParkingOut, normalize_plate
from app.services.parkings import (
    ActiveParkingExistsError,
    ParkingNotActiveError,
    ZoneNotFoundError,
    cancel_session,
    get_active_session,
    start_session,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/parkings", tags=["postoje"])


def _plate_from_path(license_plate: str) -> str:
    """Normalizuje tablicę z adresu URL; błędna tablica → 422 (jak w body)."""
    try:
        return normalize_plate(license_plate)
    except ValueError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ParkingOut)
def buy_parking(
    data: ParkingCreate, session: SessionDep, now: NowDep
) -> ParkingSession:
    """Kupno postoju od teraz na `minutes` minut w wybranej strefie."""
    try:
        parking = start_session(
            session, data.license_plate, data.zone_id, data.minutes, now
        )
    except ZoneNotFoundError:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Strefa nie istnieje lub jest nieaktywna"
        ) from None
    except ActiveParkingExistsError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Pojazd ma już trwający postój"
        ) from None

    logger.info(
        "Kupiono postój %s: %s, %s, %s zł",
        parking.id,
        parking.license_plate,
        parking.zone.name,
        parking.amount,
    )
    return parking


@router.get("/{license_plate}", response_model=ParkingOut)
def check_parking(
    license_plate: str, session: SessionDep, now: NowDep
) -> ParkingSession:
    """Kontrola: trwający postój pojazdu albo 404, gdy pojazd nie ma ważnego biletu."""
    parking = get_active_session(session, _plate_from_path(license_plate), now)
    if parking is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Brak ważnego postoju dla tej tablicy"
        )
    return parking


@router.post(
    "/{license_plate}/cancel",
    response_model=ParkingOut,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Pojazd nie ma trwającego postoju"},
        status.HTTP_409_CONFLICT: {"description": "Postój nie jest już aktywny"},
    },
)
def cancel_parking(
    license_plate: str, session: SessionDep, now: NowDep
) -> ParkingSession:
    """Anulowanie trwającego postoju ze zwrotem za niewykorzystany czas.

    W odpowiedzi są `cancelled_at` i `refund_amount`; `ends_at` zostaje takie,
    jak przy zakupie.
    """
    parking = get_active_session(session, _plate_from_path(license_plate), now)
    if parking is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Brak trwającego postoju dla tej tablicy"
        )

    try:
        cancel_session(session, parking, now)
    except ParkingNotActiveError:
        # Postój skończył się lub został anulowany między odczytem a anulowaniem
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Postój nie jest już aktywny"
        ) from None

    logger.info(
        "Anulowano postój %s: %s, zwrot %s zł",
        parking.id,
        parking.license_plate,
        parking.refund_amount,
    )
    return parking
