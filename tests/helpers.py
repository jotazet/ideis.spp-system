"""Wspólne pomocniki do testów: daty i taryfy tworzone bez bazy."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

from app.models import PricingRule, Tariff, TariffSurcharge

# Pomocnicze daty (zima, czas polski = UTC+1): środa 13.01.2027, piątek 15.01,
# sobota 16.01. Lato (UTC+2): środa 14.07.2027.
WEDNESDAY = date(2027, 1, 13)
FRIDAY = date(2027, 1, 15)
SATURDAY = date(2027, 1, 16)
SUMMER_WEDNESDAY = date(2027, 7, 14)

# Progresja jak w seed (Kraków): 2. h +1 zł, 3. h +2 zł
KRAKOW_SURCHARGES = {2: "1.00", 3: "2.00"}


def utc(day: date, hour: int, minute: int = 0) -> datetime:
    """Skrót: datetime w UTC dla danego dnia i godziny UTC."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def make_rules(
    price: str = "9.00",
    days: range = range(5),
    start: time = time(9),
    end: time = time(22),
) -> list[PricingRule]:
    """Reguły taryfy (bez bazy) – po jednej na każdy dzień z `days`.

    Domyślnie jak Strefa A w seed: pon–pt 9:00–22:00, 9,00 zł/h.
    """
    return [
        PricingRule(
            weekday=day,
            start_time=start,
            end_time=end,
            price_per_hour=Decimal(price),
        )
        for day in days
    ]


def make_tariff(
    rules: list[PricingRule] | None = None,
    version: int = 1,
    valid_from: date = date(2026, 1, 1),
    valid_to: date | None = None,
    surcharges: dict[int, str] | None = None,
) -> Tariff:
    """Taryfa (bez bazy). Domyślnie jak w seed: reguły Strefy A + progresja Kraków.

    surcharges={} – taryfa bez progresji.
    """
    if surcharges is None:
        surcharges = KRAKOW_SURCHARGES
    return Tariff(
        version=version,
        valid_from=valid_from,
        valid_to=valid_to,
        rules=make_rules() if rules is None else rules,
        surcharges=[
            TariffSurcharge(hour_number=hour, amount=Decimal(amount))
            for hour, amount in surcharges.items()
        ],
    )
