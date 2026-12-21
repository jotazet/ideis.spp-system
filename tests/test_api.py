"""Testy endpointów HTTP przez TestClient (baza SQLite w pamięci z danymi z seed).

Fixture `client` podmienia zależności aplikacji (app.dependency_overrides):
- get_session → sesja testowej bazy (fixture `db` z conftest.py),
- get_now     → stała chwila NOW, żeby ceny nie zależały od godziny uruchomienia.

TestClient tworzymy bez `with`, więc lifespan (tworzenie tabel i seed w prawdziwej
bazie) się nie uruchamia – dane wstawiamy sami do bazy testowej.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session
from app.dependencies import get_now
from app.main import app
from app.models import Zone
from app.seed import seed
from app.services.pricing import MAX_MINUTES

NOW = datetime(2027, 1, 13, 9, 0, tzinfo=UTC)  # środa 10:00 PL – strefy płatne


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    seed(db)
    app.dependency_overrides[get_session] = lambda: db
    app.dependency_overrides[get_now] = lambda: NOW
    yield TestClient(app)
    app.dependency_overrides.clear()


def zone_id(db: Session, name: str = "Strefa A") -> str:
    """Id strefy z seed jako tekst – tak, jak wysyła je klient API."""
    return str(db.scalar(select(Zone.id).where(Zone.name == name)))


def buy(
    client: TestClient,
    db: Session,
    plate: str = "KR12345",
    minutes: int | str = 60,
):
    """Skrót: POST /parkings w Strefie A.

    `minutes` może być tekstem celowo – testy 422 wysyłają złe dane (np. "abc").
    """
    return client.post(
        "/parkings",
        json={"license_plate": plate, "zone_id": zone_id(db), "minutes": minutes},
    )


# --- / i /health --------------------------------------------------------------------


def test_root_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200


def test_health_returns_200(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_app_version_is_read_from_env(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "v1.2.3")
    test_settings = Settings()
    assert test_settings.app_version == "v1.2.3"


# --- GET /products (cennik) -----------------------------------------------------------


def test_products_lists_all_zones(client):
    response = client.get("/products")

    assert response.status_code == 200
    assert [p["name"] for p in response.json()] == ["Strefa A", "Strefa B", "Strefa C"]


def test_product_contains_price_list(client):
    zone_a = client.get("/products").json()[0]

    assert zone_a["tariff_version"] == 1
    # pon–pt (weekday 0..4), 9:00–22:00, 9,00 zł/h
    assert [r["weekday"] for r in zone_a["rules"]] == [0, 1, 2, 3, 4]
    assert zone_a["rules"][0]["start_time"] == "09:00:00"
    assert zone_a["rules"][0]["end_time"] == "22:00:00"
    assert zone_a["rules"][0]["price_per_hour"] == "9.00"
    # progresja: 2. h +1 zł, 3. h +2 zł
    assert zone_a["surcharges"] == [
        {"hour_number": 2, "amount": "1.00"},
        {"hour_number": 3, "amount": "2.00"},
    ]


def test_inactive_zone_is_not_listed(client, db):
    db.scalar(select(Zone).where(Zone.name == "Strefa B")).is_active = False
    db.commit()

    names = [p["name"] for p in client.get("/products").json()]

    assert names == ["Strefa A", "Strefa C"]


def test_get_single_product(client, db):
    response = client.get(f"/products/{zone_id(db)}")

    assert response.status_code == 200
    assert response.json()["name"] == "Strefa A"


def test_get_single_product_unknown_zone_returns_404(client):
    response = client.get(f"/products/{uuid.uuid4()}")

    assert response.status_code == 404


# --- POST /parkings (kupno) ------------------------------------------------------------


def test_buy_parking_returns_201(client, db):
    # śr 10:00 PL, 90 min w Strefie A → 9 + 5 = 14.00, koniec 11:30 PL
    response = buy(client, db, minutes=90)

    assert response.status_code == 201
    body = response.json()
    assert body["license_plate"] == "KR12345"
    assert body["zone"]["name"] == "Strefa A"
    assert body["amount"] == "14.00"
    assert datetime.fromisoformat(body["starts_at"]) == NOW
    assert datetime.fromisoformat(body["ends_at"]) == NOW + timedelta(minutes=90)
    assert body["cancelled_at"] is None


def test_buy_in_unknown_zone_returns_404(client):
    response = client.post(
        "/parkings",
        json={"license_plate": "KR12345", "zone_id": str(uuid.uuid4()), "minutes": 60},
    )

    assert response.status_code == 404


def test_buy_parking_twice_returns_409(client, db):
    # drugi zakup tej samej tablicy → 409, a aktywny zostaje pierwszy postój
    first = buy(client, db, minutes=90)
    assert first.status_code == 201

    second = buy(client, db, minutes=90)

    assert second.status_code == 409
    active = client.get("/parkings/KR12345").json()
    assert active["id"] == first.json()["id"]


@pytest.mark.parametrize("minutes", [0, -5, MAX_MINUTES + 1, "abc"])
def test_buy_with_invalid_minutes_returns_422(client, db, minutes):
    response = buy(client, db, minutes=minutes)

    assert response.status_code == 422


def test_buy_without_plate_returns_422(client, db):
    response = client.post("/parkings", json={"zone_id": zone_id(db), "minutes": 60})

    assert response.status_code == 422


def test_plate_is_normalized(client, db):
    response = buy(client, db, plate="aB-3a D135")

    assert response.status_code == 201
    assert response.json()["license_plate"] == "AB3AD135"
    # kontrola też normalizuje: małe litery w adresie znajdują ten sam postój
    assert client.get("/parkings/ab3ad135").status_code == 200


@pytest.mark.parametrize(
    "plate",
    [
        "",  # pusta
        "K1",  # za krótka (< 4 znaki)
        "KR12345678",  # za długa (> 8 znaków)
        "KR!2345",  # niedozwolony znak
    ],
)
def test_invalid_plate_returns_422(client, db, plate):
    response = buy(client, db, plate=plate)

    assert response.status_code == 422


# --- GET /parkings/{tablica} (kontrola) ------------------------------------------------


def test_check_active_parking_returns_200(client, db):
    bought = buy(client, db).json()

    response = client.get("/parkings/KR12345")

    assert response.status_code == 200
    assert response.json()["id"] == bought["id"]
    assert response.json()["zone"]["name"] == "Strefa A"


def test_check_unknown_plate_returns_404(client):
    response = client.get("/parkings/KR12345")

    assert response.status_code == 404


def test_check_after_end_returns_404(client, db):
    buy(client, db, minutes=60)
    app.dependency_overrides[get_now] = lambda: NOW + timedelta(minutes=60)

    response = client.get("/parkings/KR12345")

    assert response.status_code == 404


# --- POST /parkings/{tablica}/cancel (anulowanie) ----------------------------------------


def test_cancel_returns_refund(client, db):
    # kupione 240 min za 39.00, anulowane po 60 min (zużyte 9.00) → zwrot 30.00
    buy(client, db, minutes=240)
    app.dependency_overrides[get_now] = lambda: NOW + timedelta(minutes=60)

    response = client.post("/parkings/KR12345/cancel")

    assert response.status_code == 200
    assert response.json()["refund_amount"] == "30.00"
    assert datetime.fromisoformat(response.json()["cancelled_at"]) == NOW + timedelta(
        minutes=60
    )
    # po anulowaniu pojazd nie ma już ważnego postoju
    assert client.get("/parkings/KR12345").status_code == 404


def test_cancel_without_active_parking_returns_404(client):
    response = client.post("/parkings/KR12345/cancel")

    assert response.status_code == 404
