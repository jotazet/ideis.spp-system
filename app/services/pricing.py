"""Logika cenowa: koszt postoju, czas końca i zwrot przy anulowaniu.

Czyste funkcje – bez bazy danych i bez FastAPI. Daty przyjmują i zwracają w UTC,
a z taryfami (czas lokalny) porównują po zamianie na Europe/Warsaw.
"""

import math
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from app.models import PricingRule, Tariff

LOCAL_TZ = ZoneInfo("Europe/Warsaw")

# Maksymalna długość jednego postoju w minutach.
MAX_MINUTES = 24 * 60

GROSZ = Decimal("0.01")


def _validate(starts_at: datetime, minutes: int) -> None:
    """Sprawdza dane wejściowe postoju; rzuca ValueError, gdy są błędne."""
    if starts_at.tzinfo is None:
        raise ValueError("Początek postoju musi mieć strefę czasową")
    if not 0 < minutes <= MAX_MINUTES:
        raise ValueError(f"Liczba minut musi być od 1 do {MAX_MINUTES}")


def _tariff_for(tariffs: list[Tariff], day: date) -> Tariff | None:
    """Taryfa obowiązująca w danym dniu: najwyższa wersja spośród ważnych w tym dniu.

    Nowsza wersja zastępuje starszą od swojego valid_from, nawet jeśli starsza
    formalnie nadal jest ważna. Przed valid_from nowej wersji działa poprzednia.
    """
    valid = [
        t
        for t in tariffs
        if t.valid_from <= day and (t.valid_to is None or day <= t.valid_to)
    ]
    return max(valid, key=lambda t: t.version, default=None)


def current_tariff(tariffs: list[Tariff], moment: datetime) -> Tariff | None:
    """Taryfa obowiązująca w chwili `moment` – np. do pokazania cennika „na dziś”.

    Dzień liczony jest w czasie polskim (23:30 UTC zimą to już następny dzień).

    Raises:
        ValueError: gdy moment nie ma strefy czasowej.
    """
    if moment.tzinfo is None:
        raise ValueError("Chwila musi mieć strefę czasową")
    return _tariff_for(tariffs, moment.astimezone(LOCAL_TZ).date())


def _rule_for(tariff: Tariff, moment: datetime) -> PricingRule | None:
    """Reguła taryfy pasująca do dnia tygodnia i godziny (czasu lokalnego)."""
    return next(
        (
            r
            for r in tariff.rules
            if r.weekday == moment.weekday()
            and r.start_time <= moment.time() < r.end_time
        ),
        None,
    )


def _surcharge(tariff: Tariff, paid_minutes: int) -> Decimal:
    """Dopłata z progresji taryfy dla minuty, przed którą opłacono `paid_minutes` min."""
    hour_number = paid_minutes // 60 + 1
    return next(
        (s.amount for s in tariff.surcharges if s.hour_number == hour_number),
        Decimal(0),
    )


def calculate_price(
    tariffs: list[Tariff], starts_at: datetime, minutes: int
) -> Decimal:
    """Zwraca kwotę za postój, zaokrągloną do groszy.

    Dla każdej minuty: wybiera taryfę obowiązującą w tym dniu (najnowsza ważna
    wersja), a w niej regułę dla dnia tygodnia i godziny. Minuty bez reguły są
    bezpłatne. Stawka rośnie z kolejnymi godzinami *płatnego* postoju według
    progresji taryfy; darmowe minuty (noc, weekend) nie przesuwają progresji.

    Raises:
        ValueError: gdy minutes <= 0, minutes > MAX_MINUTES
            lub starts_at nie ma strefy czasowej.
    """
    _validate(starts_at, minutes)

    total = Decimal(0)
    paid_minutes = 0
    for i in range(minutes):
        # Początek i-tej minuty postoju, w czasie polskim (taryfy są lokalne)
        moment = (starts_at + timedelta(minutes=i)).astimezone(LOCAL_TZ)
        tariff = _tariff_for(tariffs, moment.date())
        rule = _rule_for(tariff, moment) if tariff is not None else None
        if rule is not None:
            surcharge = _surcharge(tariff, paid_minutes)
            total += (rule.price_per_hour + surcharge) / 60
            paid_minutes += 1

    return total.quantize(GROSZ, rounding=ROUND_HALF_UP)


def calculate_end(starts_at: datetime, minutes: int) -> datetime:
    """Zwraca koniec postoju (UTC) na podstawie początku i liczby minut."""
    _validate(starts_at, minutes)
    return (starts_at + timedelta(minutes=minutes)).astimezone(UTC)


def calculate_refund(
    tariffs: list[Tariff],
    starts_at: datetime,
    paid_amount: Decimal,
    cancelled_at: datetime,
) -> Decimal:
    """Zwraca kwotę do zwrotu przy anulowaniu postoju w chwili `cancelled_at`.

    Zwrot = zapłacona kwota − cena za faktycznie wykorzystany czas
    (od starts_at do cancelled_at, rozpoczęta minuta liczy się jako cała).
    Wynik nigdy nie jest ujemny ani większy niż paid_amount.

    Raises:
        ValueError: gdy cancelled_at nie ma strefy czasowej lub jest przed startem.
    """
    if cancelled_at.tzinfo is None:
        raise ValueError("Chwila anulowania musi mieć strefę czasową")
    if cancelled_at < starts_at:
        raise ValueError("Nie można anulować postoju przed jego rozpoczęciem")

    # Rozpoczęta minuta liczy się jako cała: 10 min 30 s → 11 min
    used_minutes = math.ceil((cancelled_at - starts_at) / timedelta(minutes=1))
    if used_minutes == 0:
        return paid_amount.quantize(GROSZ)

    used_price = calculate_price(tariffs, starts_at, used_minutes)
    # Zwrot liczony z różnicy, więc wykorzystane + zwrot == zapłacono (co do grosza)
    return max(paid_amount - used_price, Decimal(0)).quantize(GROSZ)
