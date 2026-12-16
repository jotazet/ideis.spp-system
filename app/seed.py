"""Dane startowe: strefy z taryfą (cennik + progresja) wstawiane przy pierwszym starcie."""

import logging
from datetime import date, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PricingRule, Tariff, TariffSurcharge, Zone

logger = logging.getLogger(__name__)

WORKDAYS = range(5)  # pon–pt
VALID_FROM = date(2026, 1, 1)

# Progresja jak w krakowskiej SPP – wspólna dla wszystkich stref:
# numer godziny płatnego postoju → dopłata do stawki za 1. godzinę.
# Godziny bez wpisu (1. oraz 4. i dalsze) są bez dopłaty.
SURCHARGES = {2: Decimal("1.00"), 3: Decimal("2.00")}

# Strefy z cennikiem: stawka w zł/h obowiązuje pon–pt w podanych godzinach
# (czas lokalny). Poza tymi godzinami i w weekendy parkowanie jest bezpłatne.
ZONES = [
    {
        "name": "Strefa A",
        "price_per_hour": Decimal("9.00"),
        "start": time(9),
        "end": time(22),
    },
    {
        "name": "Strefa B",
        "price_per_hour": Decimal("8.00"),
        "start": time(9),
        "end": time(22),
    },
    {
        "name": "Strefa C",
        "price_per_hour": Decimal("7.00"),
        "start": time(9),
        "end": time(22),
    },
]


def seed(session: Session) -> None:
    """Wstawia strefy z taryfą w wersji 1, jeśli w bazie nie ma jeszcze żadnej strefy."""
    if session.scalar(select(Zone).limit(1)) is not None:
        logger.info("Seed pominięty – strefy już istnieją")
        return

    for data in ZONES:
        tariff = Tariff(
            version=1,
            valid_from=VALID_FROM,
            rules=[
                PricingRule(
                    weekday=day,
                    start_time=data["start"],
                    end_time=data["end"],
                    price_per_hour=data["price_per_hour"],
                )
                for day in WORKDAYS
            ],
            surcharges=[
                TariffSurcharge(hour_number=hour, amount=amount)
                for hour, amount in SURCHARGES.items()
            ],
        )
        session.add(Zone(name=data["name"], tariffs=[tariff]))

    session.commit()
    logger.info("Seed: dodano %d stref", len(ZONES))
