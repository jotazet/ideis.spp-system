"""Endpointy cennika: lista stref z cennikiem obowiązującym dziś."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.dependencies import NowDep, SessionDep
from app.models import Zone
from app.schemas import PricingRuleOut, SurchargeOut, ZoneProduct
from app.services.pricing import current_tariff

router = APIRouter(tags=["cennik"])


def _to_product(zone: Zone, now: datetime) -> ZoneProduct:
    """Buduje „produkt” ze strefy: jej dane + taryfa obowiązująca w chwili `now`."""
    tariff = current_tariff(zone.tariffs, now)
    if tariff is None:
        return ZoneProduct(
            id=zone.id,
            name=zone.name,
            tariff_version=None,
            valid_from=None,
            rules=[],
            surcharges=[],
        )

    rules = sorted(tariff.rules, key=lambda r: (r.weekday, r.start_time))
    surcharges = sorted(tariff.surcharges, key=lambda s: s.hour_number)
    return ZoneProduct(
        id=zone.id,
        name=zone.name,
        tariff_version=tariff.version,
        valid_from=tariff.valid_from,
        rules=[PricingRuleOut.model_validate(r) for r in rules],
        surcharges=[SurchargeOut.model_validate(s) for s in surcharges],
    )


@router.get("/products")
def list_products(session: SessionDep, now: NowDep) -> list[ZoneProduct]:
    """Cennik: wszystkie aktywne strefy z taryfą obowiązującą dziś."""
    zones = session.scalars(
        select(Zone).where(Zone.is_active).order_by(Zone.name)
    ).all()
    return [_to_product(zone, now) for zone in zones]


@router.get(
    "/products/{zone_id}",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Brak aktywnej strefy"}},
)
def get_product(zone_id: uuid.UUID, session: SessionDep, now: NowDep) -> ZoneProduct:
    """Cennik jednej strefy z taryfą obowiązującą dziś."""
    zone = session.get(Zone, zone_id)
    # Nieaktywna strefa jest dla klienta tym samym co nieistniejąca
    # (tak jak w /products i przy kupnie postoju).
    if zone is None or not zone.is_active:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Strefa nie istnieje lub jest nieaktywna"
        )
    return _to_product(zone, now)
