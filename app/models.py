"""Modele ORM: strefy, taryfy (cennik), postoje i kary."""

import enum
import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime


def utc_now() -> datetime:
    """Bieżący czas w UTC; używany jako domyślna wartość kolumn z datą."""
    return datetime.now(UTC)


class Zone(Base):
    """Strefa płatnego parkowania, np. „A”."""

    __tablename__ = "zones"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(32), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)

    tariffs: Mapped[list[Tariff]] = relationship(
        back_populates="zone", cascade="all, delete-orphan"
    )
    parking_sessions: Mapped[list[ParkingSession]] = relationship(back_populates="zone")
    fines: Mapped[list[Fine]] = relationship(back_populates="zone")


class Tariff(Base):
    """Wersja cennika strefy: reguły godzinowe i progresja, ważne od–do.

    W danym dniu obowiązuje taryfa o NAJWYŻSZEJ wersji spośród tych, których
    okres ważności obejmuje ten dzień. Nowa wersja z datą w przyszłości zaczyna
    obowiązywać dopiero od valid_from – do tego dnia działa poprzednia.
    """

    __tablename__ = "tariffs"
    __table_args__ = (
        UniqueConstraint("zone_id", "version", name="uq_tariff_zone_version"),
        CheckConstraint("version >= 1", name="ck_tariff_version"),
        CheckConstraint(
            "valid_to IS NULL OR valid_from <= valid_to", name="ck_tariff_dates"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"), index=True)
    # Numer wersji w obrębie strefy: 1, 2, 3… – wyższy wygrywa
    version: Mapped[int]

    # Okres obowiązywania (daty lokalne); valid_to = None → bezterminowo
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    zone: Mapped[Zone] = relationship(back_populates="tariffs")
    rules: Mapped[list[PricingRule]] = relationship(
        back_populates="tariff", cascade="all, delete-orphan"
    )
    surcharges: Mapped[list[TariffSurcharge]] = relationship(
        back_populates="tariff", cascade="all, delete-orphan"
    )


class PricingRule(Base):
    """Reguła taryfy: stawka za 1. godzinę w dany dzień tygodnia i godziny.

    Godziny są lokalne (Europe/Warsaw). Czas poza regułami jest bezpłatny.
    Przykład „pon–pt 8:00–20:00” to 5 reguł (weekday 0..4).
    """

    __tablename__ = "pricing_rules"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_pricing_weekday"),
        CheckConstraint("start_time < end_time", name="ck_pricing_time_range"),
        CheckConstraint("price_per_hour >= 0", name="ck_pricing_price"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tariff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tariffs.id"), index=True)

    weekday: Mapped[int]
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    price_per_hour: Mapped[Decimal] = mapped_column(Numeric(6, 2))

    tariff: Mapped[Tariff] = relationship(back_populates="rules")


class TariffSurcharge(Base):
    """Progresja taryfy: dopłata do stawki za daną godzinę płatnego postoju.

    Przykład (Kraków): hour_number=2 → +1,00 zł, hour_number=3 → +2,00 zł.
    Godziny bez wpisu (1. oraz 4. i dalsze) nie mają dopłaty.
    """

    __tablename__ = "tariff_surcharges"
    __table_args__ = (
        UniqueConstraint("tariff_id", "hour_number", name="uq_surcharge_hour"),
        CheckConstraint("hour_number >= 1", name="ck_surcharge_hour"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tariff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tariffs.id"), index=True)
    # Która godzina płatnego postoju: 1 = pierwsza, 2 = druga…
    hour_number: Mapped[int]
    amount: Mapped[Decimal] = mapped_column(Numeric(6, 2))

    tariff: Mapped[Tariff] = relationship(back_populates="surcharges")


class ParkingSession(Base):
    """Wykupiony postój: pojazd, strefa, czas od–do i zapłacona kwota.

    Anulowany postój ma ustawione cancelled_at i refund_amount; ends_at zostaje
    takie, jak przy zakupie (widać, na ile kupiono bilet).
    """

    __tablename__ = "parking_sessions"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at", name="ck_session_time_range"),
        CheckConstraint("amount >= 0", name="ck_session_amount"),
        CheckConstraint(
            "refund_amount >= 0 AND refund_amount <= amount",
            name="ck_session_refund",
        ),
        # Szukanie aktywnego postoju: WHERE license_plate = ? AND ends_at > teraz
        Index("ix_parking_sessions_plate_ends_at", "license_plate", "ends_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    license_plate: Mapped[str] = mapped_column(String(16))
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"), index=True)

    starts_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime())
    amount: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    # Anulowanie: kiedy i ile zwrócono; None → postój nieanulowany
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))

    zone: Mapped[Zone] = relationship(back_populates="parking_sessions")


class FineReason(enum.StrEnum):
    """Powód nałożenia kary."""

    NO_TICKET = "no_ticket"  # brak opłaconego postoju
    TICKET_EXPIRED = "ticket_expired"  # postój się skończył
    WRONG_ZONE = "wrong_zone"  # bilet na inną strefę
    OTHER = "other"  # inny powód – szczegóły w description


class Fine(Base):
    """Kara za parkowanie bez ważnego biletu lub z innego powodu."""

    __tablename__ = "fines"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_fine_amount"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    license_plate: Mapped[str] = mapped_column(String(16), index=True)
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"), index=True)

    reason: Mapped[FineReason] = mapped_column(
        Enum(
            FineReason,
            native_enum=False,
            length=32,
            values_callable=lambda e: [m.value for m in e],
            create_constraint=True,
            name="ck_fine_reason",
        )
    )
    description: Mapped[str | None] = mapped_column(String(255))
    amount: Mapped[Decimal] = mapped_column(Numeric(8, 2))

    issued_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    zone: Mapped[Zone] = relationship(back_populates="fines")
