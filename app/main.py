"""Punkt wejścia aplikacji: obiekt FastAPI, start aplikacji i endpointy."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import models  # noqa: F401 – rejestruje modele w Base.metadata
from app.config import settings
from app.db import Base, SessionLocal, engine
from app.routers import parkings, zones
from app.seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Przy starcie tworzy brakujące tabele i wstawia dane startowe."""
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        seed(session)
    yield


app = FastAPI(
    title="System Strefy Płatnego Parkowania",
    version=settings.app_version,
    description="API do zarządzania prostą strefą płatnego parkowania.",
    lifespan=lifespan,
)

app.include_router(zones.router)
app.include_router(parkings.router)


@app.get("/")
async def root():
    """Podstawowe informacje o aplikacji: nazwa, środowisko i wersja."""
    return {
        "name": app.title,
        "env": settings.app_env,
        "version": app.version,
    }


@app.get("/health")
async def health():
    """Sprawdzenie, czy aplikacja działa. Celowo nie odpytuje bazy."""
    return {"status": "ok"}
