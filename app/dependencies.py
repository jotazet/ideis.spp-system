"""Zależności FastAPI wspólne dla routerów: sesja bazy i bieżący czas.

W testach obie podmieniamy przez `app.dependency_overrides`:
sesję na bazę w pamięci, a czas na stałą chwilę (ceny zależą od godziny).
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_session


def get_now() -> datetime:
    """Bieżąca chwila w UTC – jedno miejsce, z którego routery biorą „teraz”."""
    return datetime.now(UTC)


# Skróty do sygnatur endpointów: `session: SessionDep, now: NowDep`
SessionDep = Annotated[Session, Depends(get_session)]
NowDep = Annotated[datetime, Depends(get_now)]
