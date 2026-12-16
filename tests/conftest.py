"""Fixture'y wspólne dla wszystkich testów (pytest wczytuje ten plik sam)."""

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Tariff, Zone
from tests.helpers import make_tariff


@pytest.fixture
def zone_a_tariffs() -> list[Tariff]:
    """Taryfy Strefy A jak w seed (bez bazy): wersja 1, pon–pt 9–22, 9 zł/h + progresja."""
    return [make_tariff()]


@pytest.fixture
def db() -> Iterator[Session]:
    """Pusta baza SQLite w pamięci z utworzonymi tabelami – nowa dla każdego testu.

    StaticPool + check_same_thread=False: wszystkie połączenia widzą tę samą bazę
    w pamięci (inaczej każde połączenie miałoby własną, pustą bazę).
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def zone_a(db: Session) -> Zone:
    """Strefa A z taryfą jak w seed, zapisana w bazie testowej."""
    zone = Zone(name="Strefa A", tariffs=[make_tariff()])
    db.add(zone)
    db.commit()
    return zone
