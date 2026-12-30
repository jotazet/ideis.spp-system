"""Połączenie z bazą danych: engine, sesje i wspólne typy kolumn."""

from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import URL, DateTime, create_engine
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy.types import TypeDecorator

from app.config import settings


class Base(DeclarativeBase):
    """Klasa bazowa wszystkich modeli ORM."""


class UTCDateTime(TypeDecorator[datetime]):
    """DateTime, który zawsze zapisuje i zwraca czas w UTC (także w SQLite)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        """Przy zapisie: odrzuca daty bez strefy czasowej i zamienia na UTC."""
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Data musi mieć strefę czasową (użyj datetime.now(UTC))")
        return value.astimezone(UTC)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        """Przy odczycie: dokleja UTC do dat, które SQLite zwraca bez strefy."""
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def _engine_options(url: URL) -> dict:
    """Ustawienia engine zależne od rodzaju bazy (SQLite lub Azure SQL)."""
    if url.get_backend_name() == "sqlite":
        # FastAPI obsługuje żądania w wielu wątkach – SQLite domyślnie tego zabrania
        return {"connect_args": {"check_same_thread": False}}
    return {
        # Nie trzymamy otwartych połączeń, żeby baza mogła się auto-pauzować
        "poolclass": NullPool,
        # Uśpiona baza budzi się dłużej niż domyślne 15 s. Sterownik ODBC ignoruje
        # "Connection Timeout" w adresie, dlatego czas (w sekundach) podajemy tutaj
        "connect_args": {"timeout": 60},
    }


engine = create_engine(settings.database_url, **_engine_options(settings.database_url))
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """Zależność FastAPI: otwiera sesję na czas jednego żądania i ją zamyka."""
    with SessionLocal() as session:
        yield session
