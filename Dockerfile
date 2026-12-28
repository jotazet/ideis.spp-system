# --- Etap 1: builder – instaluje zależności do .venv przy pomocy uv ---------------
FROM python:3.15-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /bin/uv

WORKDIR /app

# Pliki .pyc kompilowane przy budowaniu (szybszy start), kopie zamiast linków
# do cache uv, Python z obrazu zamiast pobieranego przez uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

# Najpierw tylko pliki zależności: zmiana w app/ nie unieważnia instalacji paczek
COPY pyproject.toml uv.lock ./
# Dokładnie wersje z uv.lock, bez narzędzi dev (pytest, ruff) i bez samego projektu
RUN uv sync --locked --no-dev --no-install-project

# --- Etap 2: obraz końcowy – tylko Python, .venv i kod aplikacji -----------------
FROM python:3.15-slim

# Sterownik ODBC Driver 18 dla pyodbc (Azure SQL). Na początku etapu, bo zmienia się
# rzadko (cache) i jako root (apt-get). curl jest potrzebny tylko do pobrania
# repozytorium Microsoftu, więc usuwamy go w tym samym RUN, razem z listami apt.
# libgssapi-krb5-2 (ładowanie sterownika) i libcurl4t64 (token tożsamości aplikacji)
# podajemy jawnie: paczka sterownika ich nie wymaga, a autoremove by je usunął.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && . /etc/os-release \
    && curl -sSL -o /tmp/packages-microsoft-prod.deb \
        "https://packages.microsoft.com/config/debian/${VERSION_ID}/packages-microsoft-prod.deb" \
    && dpkg -i /tmp/packages-microsoft-prod.deb \
    && rm /tmp/packages-microsoft-prod.deb \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends \
        msodbcsql18 libgssapi-krb5-2 libcurl4t64 \
    && apt-get purge -y curl \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Gotowe paczki z etapu builder; bin/ z .venv na początku PATH, więc `python`
# i `uvicorn` to te z .venv
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# Lokalny SQLite (gdy brak DB_HOST) trzymamy w osobnym katalogu na dane
ENV SQLITE_PATH=/app/data/spp.db

# Zwykły użytkownik – aplikacja nie działa jako root; może pisać tylko do data/
RUN useradd app \
    && mkdir /app/data \
    && chown app /app/data

# Kod należy do roota: użytkownik app może go czytać, ale nie zmienić
COPY app/ ./app/

# Wersja z `docker build --build-arg APP_VERSION=...`; ARG znika po budowaniu,
# więc przepisujemy ją do ENV, które aplikacja czyta w działającym kontenerze
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION

USER app

EXPOSE 8000

# 0.0.0.0 – nasłuch na wszystkich interfejsach kontenera, nie tylko na jego localhost
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
