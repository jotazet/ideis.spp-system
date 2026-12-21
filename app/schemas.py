"""Schematy Pydantic: kształt danych wchodzących do API i z niego wychodzących.

Modele *Out czytają obiekty ORM (`from_attributes=True`), więc endpoint może
zwrócić np. ParkingSession, a FastAPI sam przerobi go na JSON według schematu.
"""

import re
import uuid
from datetime import date, datetime, time
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.pricing import MAX_MINUTES


class ORMModel(BaseModel):
    """Baza schematów wyjściowych – pozwala budować je z obiektów SQLAlchemy."""

    model_config = ConfigDict(from_attributes=True)


# --- Tablica rejestracyjna ------------------------------------------------------


def normalize_plate(value: str) -> str:
    """Sprowadza tablicę do jednej postaci, żeby „kr 12345” i „KR12345” to był ten sam pojazd."""

    normalized = value.upper().replace(" ", "").replace("-", "")

    if not re.fullmatch(r"[A-Z0-9]{4,8}", normalized):
        raise ValueError("Nieprawidłowy format tablicy")

    return normalized


# --- Cennik (/products) -----------------------------------------------------------


class PricingRuleOut(ORMModel):
    """Stawka w danym dniu tygodnia i godzinach (czas polski)."""

    weekday: int = Field(description="0 = poniedziałek … 6 = niedziela")
    start_time: time
    end_time: time
    price_per_hour: Decimal


class SurchargeOut(ORMModel):
    """Dopłata z progresji za daną godzinę płatnego postoju."""

    hour_number: int
    amount: Decimal


class ZoneProduct(BaseModel):
    """Strefa z cennikiem obowiązującym dziś – jeden „produkt” w /products."""

    id: uuid.UUID
    name: str
    tariff_version: int | None = Field(description="None – strefa nie ma dziś taryfy")
    valid_from: date | None
    rules: list[PricingRuleOut]
    surcharges: list[SurchargeOut]


# --- Postoje (/parkings) ----------------------------------------------------------


class ParkingCreate(BaseModel):
    """Dane do kupna postoju (body POST /parkings)."""

    license_plate: str = Field(examples=["KR12345"])
    zone_id: uuid.UUID
    minutes: int = Field(gt=0, le=MAX_MINUTES, examples=[60])

    @field_validator("license_plate")
    @classmethod
    def _normalize_plate(cls, value: str) -> str:
        return normalize_plate(value)


class ZoneShort(ORMModel):
    """Strefa w skrócie – do zagnieżdżenia w postoju."""

    id: uuid.UUID
    name: str


class ParkingOut(ORMModel):
    """Postój zwracany przez API (kupno, kontrola, anulowanie)."""

    id: uuid.UUID
    license_plate: str
    zone: ZoneShort
    starts_at: datetime
    ends_at: datetime
    amount: Decimal
    cancelled_at: datetime | None
    refund_amount: Decimal | None
