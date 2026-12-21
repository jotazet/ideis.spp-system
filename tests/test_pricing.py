"""Testy jednostkowe logiki cenowej z app/services/pricing.py.

Cennik w testach jak w seed: Strefa A, pon–pt 9:00–22:00 (czas polski), 9,00 zł/h.
Daty podajemy w UTC: zimą czas polski = UTC+1, latem UTC+2.

"""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.services.pricing import (
    MAX_MINUTES,
    calculate_end,
    calculate_price,
    calculate_refund,
    current_tariff,
)
from tests.helpers import (
    FRIDAY,
    SATURDAY,
    SUMMER_WEDNESDAY,
    WEDNESDAY,
    make_rules,
    make_tariff,
    utc,
)

# Fixture zone_a_tariffs (taryfa Strefy A jak w seed) jest w tests/conftest.py.


# --- A. Podstawy -------------------------------------------------------------


def test_parking_fully_inside_paid_hours(zone_a_tariffs):
    # Środa 13.01.2027, 10:00 czasu polskiego = 09:00 UTC (zimą UTC+1)
    starts_at = datetime(2027, 1, 13, 9, 0, tzinfo=UTC)

    price = calculate_price(zone_a_tariffs, starts_at, minutes=90)

    # 1. godzina 9,00 zł + pół 2. godziny po 10,00 zł/h = 9,00 + 5,00
    assert price == Decimal("14.00")


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (60, Decimal("9.00")),  # 9
        (120, Decimal("19.00")),  # 9 + 10
        (180, Decimal("30.00")),  # 9 + 10 + 11
        (240, Decimal("39.00")),  # 9 + 10 + 11 + 9 (od 4. godziny znów stawka bazowa)
    ],
)
def test_progressive_rates(zone_a_tariffs, minutes, expected):
    # Progresja jak w Krakowie: 2. h +1 zł, 3. h +2 zł, 4. i dalsze bez dopłaty
    assert calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), minutes) == expected


def test_free_time_does_not_advance_progression(zone_a_tariffs):
    # 8:00–11:00 PL: 8:00–9:00 darmowe, więc 9:00–10:00 to 1. płatna godzina
    # → 9 + 10 = 19.00 (a nie 10 + 11, gdyby liczyć od startu postoju)
    assert calculate_price(zone_a_tariffs, utc(WEDNESDAY, 7), 180) == Decimal("19.00")


def test_one_full_hour(zone_a_tariffs):
    # śr 10:00 PL, 60 min → 9.00
    assert calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), 60) == Decimal("9.00")


def test_price_is_rounded_to_grosz(zone_a_tariffs):
    # śr 10:00 PL, 10 min → 1.17 (1,1666… w górę)
    tariffs = [make_tariff(make_rules(price="7.00"))]
    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 10) == Decimal("1.17")


def test_price_always_has_two_decimal_places(zone_a_tariffs):
    # śr 10:00 PL, 60 min → wynik ma 2 miejsca po przecinku
    price = calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), 60)
    assert price.as_tuple().exponent == -2


# --- B. Granice płatnych godzin ------------------------------------------------


@pytest.mark.parametrize(
    ("starts_at", "minutes", "expected"),
    [
        (utc(WEDNESDAY, 7, 30), 60, Decimal("4.50")),  # 8:30 PL – płatne 9:00–9:30
        (utc(WEDNESDAY, 20, 30), 60, Decimal("4.50")),  # 21:30 PL – płatne do 22:00
        (utc(WEDNESDAY, 6), 60, Decimal("0.00")),  # 7:00 PL – całość przed
        (utc(WEDNESDAY, 21), 60, Decimal("0.00")),  # 22:00 PL – end_time poza zakresem
        (utc(WEDNESDAY, 20), 60, Decimal("9.00")),  # 21:00 PL – dokładnie do końca
        (utc(WEDNESDAY, 8), 60, Decimal("9.00")),  # 9:00 PL – dokładnie od początku
    ],
)
def test_paid_hours_boundaries(zone_a_tariffs, starts_at, minutes, expected):
    assert calculate_price(zone_a_tariffs, starts_at, minutes) == expected


# --- C. Dni tygodnia i wiele dni ------------------------------------------------


def test_saturday_is_free(zone_a_tariffs):
    # sob 16.01.2027, 10:00 PL, 60 min → 0.00
    assert calculate_price(zone_a_tariffs, utc(SATURDAY, 9), 60) == Decimal("0.00")


def test_sunday_is_free(zone_a_tariffs):
    # nd 17.01.2027, 10:00 PL, 60 min → 0.00
    sunday = date(2027, 1, 17)

    assert calculate_price(zone_a_tariffs, utc(sunday, 9), 60) == Decimal("0.00")


def test_friday_evening_into_saturday(zone_a_tariffs):
    # pt 15.01.2027, 21:00 PL, 180 min → 9.00 (płatna tylko 1 h w piątek)
    assert calculate_price(zone_a_tariffs, utc(FRIDAY, 20), 180) == Decimal("9.00")


def test_overnight_on_weekdays(zone_a_tariffs):
    # wt 12.01.2027, 21:00 PL, 13 h (do śr 10:00) → 19.00
    # (1. płatna godzina we wt 9 zł, 2. płatna godzina w śr 10 zł)
    tuesday = date(2027, 1, 12)

    price = calculate_price(zone_a_tariffs, utc(tuesday, 20), 13 * 60)

    assert price == Decimal("19.00")


def test_different_rates_on_different_days():
    # pon–pt 9–22 po 9 zł + sobota 10–14 po 5 zł
    # pt 15.01.2027, 21:00 PL do sob 12:00 PL → 22.00
    # (pt 1. h: 9; sob 2. h: 5 + 1; sob 3. h: 5 + 2)
    saturday_rules = make_rules(
        price="5.00", days=range(5, 6), start=time(10), end=time(14)
    )
    tariffs = [make_tariff(make_rules() + saturday_rules)]

    price = calculate_price(tariffs, utc(FRIDAY, 20), 15 * 60)

    assert price == Decimal("22.00")


# --- D. Strefy czasowe ----------------------------------------------------------


def test_winter_time(zone_a_tariffs):
    # 13.01.2027, 09:00 UTC = 10:00 PL (UTC+1), 60 min → 9.00
    assert calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), 60) == Decimal("9.00")


def test_summer_time(zone_a_tariffs):
    # 14.07.2027 (środa), 08:00 UTC = 10:00 PL (UTC+2), 60 min → 9.00
    price = calculate_price(zone_a_tariffs, utc(SUMMER_WEDNESDAY, 8), 60)

    assert price == Decimal("9.00")


def test_same_utc_hour_differs_between_winter_and_summer(zone_a_tariffs):
    # 07:30 UTC, 60 min: zimą (13.01) = 8:30 PL → 4.50, latem (14.07) = 9:30 PL → 9.00
    winter = calculate_price(zone_a_tariffs, utc(WEDNESDAY, 7, 30), 60)
    summer = calculate_price(zone_a_tariffs, utc(SUMMER_WEDNESDAY, 7, 30), 60)

    assert winter == Decimal("4.50")
    assert summer == Decimal("9.00")


# --- E. Wersje taryf ------------------------------------------------------------
# Zasada: w danym dniu obowiązuje NAJWYŻSZA wersja spośród taryf ważnych w tym dniu.
# Wszystkie postoje: środa 13.01.2027, 10:00 PL (= 09:00 UTC), 60 min.

V1 = {"version": 1, "valid_from": date(2026, 1, 1)}  # 9 zł/h, bezterminowo


def test_newer_version_replaces_older_still_valid():
    # v1 nadal formalnie ważna, ale v2 (12 zł) obowiązuje od 1.01.2027 → v2
    tariffs = [
        make_tariff(**V1),
        make_tariff(make_rules("12.00"), version=2, valid_from=date(2027, 1, 1)),
    ]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 60) == Decimal("12.00")


def test_future_version_does_not_apply_before_its_start():
    # v2 zacznie obowiązywać dopiero 1.02.2027 → 13.01 liczy się jeszcze v1
    tariffs = [
        make_tariff(**V1),
        make_tariff(make_rules("12.00"), version=2, valid_from=date(2027, 2, 1)),
    ]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 60) == Decimal("9.00")


def test_version_matters_not_valid_from_date():
    # v2 ma WCZEŚNIEJSZĄ datę startu niż v1, ale wyższą wersję → wygrywa v2
    tariffs = [
        make_tariff(version=1, valid_from=date(2026, 12, 1)),
        make_tariff(make_rules("12.00"), version=2, valid_from=date(2026, 6, 1)),
    ]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 60) == Decimal("12.00")


def test_expired_newer_version_falls_back_to_older():
    # v2 obowiązywała tylko w 2. połowie 2026 → w 2027 wraca v1
    tariffs = [
        make_tariff(**V1),
        make_tariff(
            make_rules("12.00"),
            version=2,
            valid_from=date(2026, 6, 1),
            valid_to=date(2026, 12, 31),
        ),
    ]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 60) == Decimal("9.00")


def test_new_version_starts_during_parking():
    # śr 21:00 PL → czw 10:00 PL; v2 (12 zł) od czwartku 14.01.2027
    # śr 21–22: v1, 1. płatna godzina → 9; czw 9–10: v2, 2. płatna godzina → 12 + 1
    tariffs = [
        make_tariff(**V1),
        make_tariff(make_rules("12.00"), version=2, valid_from=date(2027, 1, 14)),
    ]

    price = calculate_price(tariffs, utc(WEDNESDAY, 20), 13 * 60)

    assert price == Decimal("22.00")


def test_no_valid_tariff_means_free():
    # jedyna taryfa zaczyna obowiązywać w 2028 → postój bezpłatny
    tariffs = [make_tariff(valid_from=date(2028, 1, 1))]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 60) == Decimal("0.00")


def test_no_tariffs_means_free():
    assert calculate_price([], utc(WEDNESDAY, 9), 60) == Decimal("0.00")


# --- E2. Progresja z taryfy (dane z bazy, nie z kodu) -----------------------------


def test_tariff_without_surcharges_has_flat_rate():
    tariffs = [make_tariff(surcharges={})]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 120) == Decimal("18.00")


def test_custom_surcharges_are_used():
    # 2. godzina +3 zł → 9 + 12
    tariffs = [make_tariff(surcharges={2: "3.00"})]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 120) == Decimal("21.00")


def test_surcharges_come_from_active_version():
    # v2 bez progresji zastępuje v1 z progresją → 2 h po 9 zł
    tariffs = [
        make_tariff(**V1),
        make_tariff(version=2, valid_from=date(2027, 1, 1), surcharges={}),
    ]

    assert calculate_price(tariffs, utc(WEDNESDAY, 9), 120) == Decimal("18.00")


# --- F. Błędne dane ----------------------------------------------------------------


@pytest.mark.parametrize("minutes", [0, -10])
def test_invalid_minutes_raise(zone_a_tariffs, minutes):
    with pytest.raises(ValueError):
        calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), minutes)


def test_too_long_parking_raises(zone_a_tariffs):
    # maksymalny postój to MAX_MINUTES (24 h) – dokładnie tyle jeszcze wolno
    calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), MAX_MINUTES)

    with pytest.raises(ValueError):
        calculate_price(zone_a_tariffs, utc(WEDNESDAY, 9), MAX_MINUTES + 1)


def test_naive_datetime_raises(zone_a_tariffs):
    # datetime bez tzinfo – nie wiadomo, który to moment
    with pytest.raises(ValueError):
        calculate_price(zone_a_tariffs, datetime(2027, 1, 13, 10, 0), 60)


# --- G. calculate_end ----------------------------------------------------------------


def test_end_is_start_plus_minutes():
    # śr 9:00 UTC + 90 min → 10:30 UTC
    starts_at = utc(WEDNESDAY, 9, 0)

    ends_at = calculate_end(starts_at, 90)

    assert ends_at == utc(WEDNESDAY, 10, 30)


def test_end_crosses_midnight():
    # śr 23:30 UTC + 60 min → czw 00:30 UTC
    starts_at = utc(WEDNESDAY, 23, 30)

    ends_at = calculate_end(starts_at, 60)

    assert ends_at == utc(WEDNESDAY + timedelta(days=1), 0, 30)


def test_end_is_in_utc():
    # start podany w czasie polskim (10:00 PL = 9:00 UTC) → wynik w UTC
    starts_at = datetime(2027, 1, 13, 10, 0, tzinfo=ZoneInfo("Europe/Warsaw"))

    ends_at = calculate_end(starts_at, 30)

    assert ends_at.tzinfo == UTC
    assert ends_at == utc(WEDNESDAY, 9, 30)


def test_end_allows_max_minutes():
    starts_at = utc(WEDNESDAY, 9, 0)

    ends_at = calculate_end(starts_at, MAX_MINUTES)

    assert ends_at == starts_at + timedelta(minutes=MAX_MINUTES)


@pytest.mark.parametrize("minutes", [0, -1, MAX_MINUTES + 1])
def test_end_invalid_minutes_raise(minutes):
    with pytest.raises(ValueError):
        calculate_end(utc(WEDNESDAY, 9, 0), minutes)


def test_end_naive_datetime_raises():
    # data bez strefy czasowej – nie wiadomo, który to moment
    with pytest.raises(ValueError):
        calculate_end(datetime(2027, 1, 13, 9, 0), 60)


# --- H. calculate_refund (anulowanie) -------------------------------------------------
# Zwrot = zapłacono − cena za wykorzystany czas (rozpoczęta minuta = cała minuta).
# Wszystkie postoje: środa 13.01.2027, cennik Strefy A (9,00 zł/h, pon–pt 9–22 PL).


def test_refund_for_unused_time(zone_a_tariffs):
    # 10:00 PL, kupione 240 min za 39.00, anulowane po 60 min (zużyte 9.00)
    starts_at = utc(WEDNESDAY, 9)

    refund = calculate_refund(
        zone_a_tariffs, starts_at, Decimal("39.00"), starts_at + timedelta(minutes=60)
    )

    assert refund == Decimal("30.00")


def test_refund_when_cancelled_immediately(zone_a_tariffs):
    # anulowanie w chwili startu – nic nie zużyto, zwrot całej kwoty
    starts_at = utc(WEDNESDAY, 9)

    refund = calculate_refund(zone_a_tariffs, starts_at, Decimal("36.00"), starts_at)

    assert refund == Decimal("36.00")


def test_started_minute_counts_as_full(zone_a_tariffs):
    # anulowane po 10 min 30 s → zużyte 11 min = 1.65 → zwrot 9.00 − 1.65
    starts_at = utc(WEDNESDAY, 9)
    cancelled_at = starts_at + timedelta(minutes=10, seconds=30)

    refund = calculate_refund(zone_a_tariffs, starts_at, Decimal("9.00"), cancelled_at)

    assert refund == Decimal("7.35")


def test_refund_when_remaining_time_is_free(zone_a_tariffs):
    # 21:00 PL, kupione 180 min za 9.00 (płatna tylko 21–22), anulowane o 22:30 PL
    # → płatną godzinę wykorzystano, reszta i tak była darmowa → brak zwrotu
    starts_at = utc(WEDNESDAY, 20)

    refund = calculate_refund(
        zone_a_tariffs, starts_at, Decimal("9.00"), starts_at + timedelta(minutes=90)
    )

    assert refund == Decimal("0.00")


def test_refund_is_never_negative(zone_a_tariffs):
    # zapłacono mniej (5.00), niż wynosi cena za wykorzystaną godzinę (9.00),
    # np. po zmianie cennika → zwrot 0.00, a nie −4.00
    starts_at = utc(WEDNESDAY, 9)

    refund = calculate_refund(
        zone_a_tariffs, starts_at, Decimal("5.00"), starts_at + timedelta(minutes=60)
    )

    assert refund == Decimal("0.00")


@pytest.mark.parametrize("used_minutes", [1, 17, 60, 119, 240])
def test_used_plus_refund_equals_paid(zone_a_tariffs, used_minutes):
    # niezależnie od momentu anulowania: cena zużyta + zwrot == zapłacono
    starts_at = utc(WEDNESDAY, 9)
    paid = calculate_price(zone_a_tariffs, starts_at, 240)
    cancelled_at = starts_at + timedelta(minutes=used_minutes)

    refund = calculate_refund(zone_a_tariffs, starts_at, paid, cancelled_at)
    used = calculate_price(zone_a_tariffs, starts_at, used_minutes)

    assert used + refund == paid


def test_refund_has_two_decimal_places(zone_a_tariffs):
    starts_at = utc(WEDNESDAY, 9)

    refund = calculate_refund(zone_a_tariffs, starts_at, Decimal(36), starts_at)

    assert refund.as_tuple().exponent == -2


def test_refund_before_start_raises(zone_a_tariffs):
    starts_at = utc(WEDNESDAY, 9)

    with pytest.raises(ValueError):
        calculate_refund(
            zone_a_tariffs, starts_at, Decimal("9.00"), starts_at - timedelta(minutes=1)
        )


def test_refund_naive_cancelled_at_raises(zone_a_tariffs):
    with pytest.raises(ValueError):
        calculate_refund(
            zone_a_tariffs,
            utc(WEDNESDAY, 9),
            Decimal("9.00"),
            datetime(2027, 1, 13, 10, 0),  # bez strefy czasowej
        )


# --- I. current_tariff (cennik „na dziś”) ----------------------------------------------


def test_current_tariff_uses_polish_date():
    # 13.01.2027, 23:30 UTC = 14.01 00:30 PL → obowiązuje już v2 (od 14.01)
    tariffs = [
        make_tariff(**V1),
        make_tariff(version=2, valid_from=date(2027, 1, 14)),
    ]

    assert current_tariff(tariffs, utc(WEDNESDAY, 23, 30)).version == 2
    assert current_tariff(tariffs, utc(WEDNESDAY, 22, 30)).version == 1


def test_current_tariff_none_when_no_valid_tariff():
    tariffs = [make_tariff(valid_from=date(2028, 1, 1))]

    assert current_tariff(tariffs, utc(WEDNESDAY, 9)) is None
