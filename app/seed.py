"""Dane startowe: strefy z cennikiem wstawiane przy pierwszym uruchomieniu."""

import logging
from datetime import date, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PricingRule, Zone

logger = logging.getLogger(__name__)

WORKDAYS = range(5)  # pon–pt
VALID_FROM = date(2026, 1, 1)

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
    """Wstawia strefy z cennikiem, jeśli w bazie nie ma jeszcze żadnej strefy."""
    if session.scalar(select(Zone).limit(1)) is not None:
        logger.info("Seed pominięty – strefy już istnieją")
        return

    for data in ZONES:
        zone = Zone(name=data["name"])
        zone.pricing_rules = [
            PricingRule(
                weekday=day,
                start_time=data["start"],
                end_time=data["end"],
                price_per_hour=data["price_per_hour"],
                valid_from=VALID_FROM,
            )
            for day in WORKDAYS
        ]
        session.add(zone)

    session.commit()
    logger.info("Seed: dodano %d stref", len(ZONES))
