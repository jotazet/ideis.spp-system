# Plan projektu – SPP (System Strefy Płatnego Parkowania)

Ten dokument mówi **co, gdzie i w jakiej kolejności** zrobić. Logikę (jak liczyć cenę, jakie
reguły walidacji, jak wygląda model danych) wymyślasz sam – w miejscach oznaczonych
🧠 **Do przemyślenia** są tylko pytania naprowadzające, bez gotowych odpowiedzi.

Każdy etap = **jedno issue → jeden branch → jeden Pull Request**. Dzięki temu „przy okazji”
spełniasz wymagania 1 i 2 (backlog, powiązanie PR z zadaniami, merge do `main`).

---

## Spis treści

0. [Docelowa architektura i koszty](#0-docelowa-architektura-i-koszty)
1. [GitHub: repozytorium i backlog](#1-github-repozytorium-i-backlog)
2. [Środowisko lokalne i struktura projektu](#2-środowisko-lokalne-i-struktura-projektu)
3. [Aplikacja – kolejność pisania](#3-aplikacja--kolejność-pisania)
4. [Testy](#4-testy)
5. [Docker](#5-docker)
6. [CI – GitHub Actions](#6-ci--github-actions)
7. [Azure – zakładanie usług (portal)](#7-azure--zakładanie-usług-portal)
8. [GitHub – ustawienia pod wdrożenie](#8-github--ustawienia-pod-wdrożenie)
9. [CD – automatyczne wdrożenie](#9-cd--automatyczne-wdrożenie)
10. [Monitoring i logi](#10-monitoring-i-logi)
11. [Prezentacja](#11-prezentacja)
12. [Pułapki – przeczytaj zanim utkniesz](#12-pułapki--przeczytaj-zanim-utkniesz)

Mapowanie na wymagania: 1 → etap 1 · 2 → etapy 1–3 · 3 → etapy 3–4 · 4 → etap 6 ·
5 → etapy 7–9 · 6 → etap 11 · 7 → etap 5 · 8 → etap 10 · 9 → etapy 7–9.

---

## 0. Docelowa architektura i koszty

```
 Ty ── PR ──► GitHub Actions CI: ruff + pytest + raport + docker build
       merge ──► GitHub Actions CD: CI ► build obrazu ► push do GHCR ► deploy ► smoke test
                                                         │                 │
                                          ghcr.io (darmowy)    Azure App Service F1 (kontener)
                                                                    │  zmienne środowiskowe
                                                                    │  (wartości z GitHub Secrets)
                                                                    ├──► Azure SQL Database (free offer)
                                                                    └──► Application Insights ► Log Analytics
 GitHub ── OIDC (bez hasła) ──► Managed Identity (rola Website Contributor tylko na web app)
```

| Usługa | Plan | Koszt | Bezpiecznik |
|---|---|---|---|
| App Service (Linux, kontener) | F1 Free | 0 USD | plan nie ma płatnych składników |
| Azure SQL Database | free offer (serverless) | 0 USD | „Auto-pause the database until next month” |
| Application Insights + Log Analytics | pay-as-you-go | 0 USD (5 GB/mies. gratis) | dzienny limit 0,1 GB na workspace |
| Managed Identity (OIDC) | – | 0 USD | – |
| Budżet w Cost Management | 2 USD/mies. | 0 USD | alert e-mail |
| GitHub Actions, Secrets, GHCR, Projects | publiczne repo | 0 USD | – |

---

## 1. GitHub: repozytorium i backlog

Zrób to **przed** pierwszą linijką kodu.

### 1.1 Tablica GitHub Projects
1. Profil → **Projects** → **New project** → szablon **Board**. Nazwa np. „SPP – backlog”.
2. W projekcie: **⋯ → Settings → Manage access / Linked repositories** → podłącz `ideis.spp-system`.
3. **⋯ → Workflows** (wbudowane automatyzacje) – włącz:
   - *Item added to project* → Status **Todo**
   - *Item closed* → **Done**
   - *Pull request merged* → **Done**
   - *Auto-add to project* (filtr `is:issue,pr repo:jotazet/ideis.spp-system`) – nowe issues same trafią na tablicę.

### 1.2 Issues (backlog)
Utwórz issue dla każdego etapu tego planu (2–11). W treści wklej checklistę z „✅ Gotowe, gdy”
danego etapu. Opcjonalnie etykiety: `app`, `ci-cd`, `azure`, `docs`.

> Da się to zautomatyzować (`gh issue create` + `gh project item-add`), ale ręcznie nauczysz się
> więcej, a to tylko ~10 issues.

### 1.3 Ustawienia repozytorium
- **Settings → General → Pull Requests**: zaznacz *Automatically delete head branches*.
- **Settings → Rules → Rulesets → New branch ruleset** (cel: `main`):
  - *Restrict deletions*, *Block force pushes*
  - *Require a pull request before merging* (0 wymaganych approvals – pracujesz sam)
  - *Require status checks to pass* – **dodasz po etapie 6**, gdy CI pierwszy raz się wykona
    (wtedy pojawi się nazwa checka do wybrania).

### 1.4 Rytm pracy (dla każdego etapu)
```bash
git switch main && git pull
git switch -c feature/<nr-issue>-<krotki-opis>      # np. feature/4-model-danych
# ... praca, małe commity: "feat: cennik stref (#4)"
git push -u origin HEAD
gh pr create --fill                                 # w opisie PR: "Closes #4"
```
`Closes #4` w opisie PR powoduje, że po merge issue zamknie się samo, a karta przejdzie do Done.

✅ **Gotowe, gdy**: tablica istnieje, issues są na niej, `main` chroniony rulesetem.

---

## 2. Środowisko lokalne i struktura projektu

### 2.1 Narzędzia
- **uv** – menedżer pakietów i wersji Pythona. `uv init`, `uv add <pakiet>`, `uv add --dev <pakiet>`,
  `uv run <polecenie>`. Plik `.python-version` z `3.15` (taki sam jak w obrazie Dockera).
- Zależności aplikacji: `fastapi`, `uvicorn[standard]`, `sqlalchemy`, sterownik do Azure SQL
  (patrz 5.2), `azure-monitor-opentelemetry` (dodasz w etapie 10).
- Zależności deweloperskie: `pytest`, `pytest-cov`, `httpx` (wymagany przez `TestClient`;
  jeśli Starlette wyświetli ostrzeżenie o innym pakiecie – zainstaluj ten, który wskaże), `ruff`.
- Konfiguracja `pytest` i `ruff` – w `pyproject.toml` (sekcje `[tool.pytest.ini_options]`, `[tool.ruff]`).

### 2.2 Struktura plików (co gdzie)

```
app/
  __init__.py
  main.py              # tworzy obiekt FastAPI, podpina routery, konfiguruje logowanie/monitoring
  config.py            # czyta zmienne środowiskowe (DATABASE_URL, APP_ENV, APP_VERSION, ...)
  db.py                # engine, fabryka sesji, klasa bazowa modeli, zależność get_session()
  models.py            # tabele ORM: Zone (strefa), Parking (postój)
  schemas.py           # modele Pydantic: co API przyjmuje i co zwraca
  services/
    __init__.py
    pricing.py         # CZYSTA logika: cena, czas końca, walidacja minut – bez bazy i bez FastAPI
  routers/
    __init__.py
    zones.py           # GET /products  (cennik stref)
    parkings.py        # POST /parkings, GET /parkings/{tablica}
  seed.py              # startowe strefy z cennikiem (wstawiane, gdy tabela pusta)
tests/
  conftest.py          # fixture'y: baza SQLite w pamięci, TestClient z podmienioną sesją
  test_pricing.py      # testy jednostkowe logiki z services/pricing.py
  test_api.py          # testy endpointów
.env.example           # przykładowe zmienne (bez prawdziwych haseł) – commitujesz
.env                   # Twoje lokalne wartości – NIE commitujesz (jest w .gitignore)
```

**Najważniejsza zasada podziału**: routery są „cienkie” (odbierz dane → wywołaj logikę → zapisz →
zwróć), a reguły biznesowe siedzą w `services/`. Funkcje w `services/` nie wiedzą nic o HTTP ani
bazie – przyjmują zwykłe wartości i zwracają wynik. Dzięki temu testy jednostkowe są proste
i szybkie (wymaganie 3).

✅ **Gotowe, gdy**: `uv run uvicorn app.main:app --reload` startuje (nawet z pustą aplikacją),
`uv run pytest` i `uv run ruff check .` działają.

---

## 3. Aplikacja – kolejność pisania

Pisz w tej kolejności – każdy krok da się uruchomić i sprawdzić w `/docs` (Swagger).

### 3.1 Szkielet: `GET /` i `GET /health`
- `main.py`: obiekt `FastAPI` z tytułem i wersją.
- `GET /` – podstawowe informacje (nazwa, środowisko, wersja). Wersję i środowisko czytaj z
  `config.py` – w CD podasz tam SHA commita, więc na prezentacji pokażesz, która wersja działa.
- `GET /health` – zwraca stały status. **Nie dotyka bazy** (patrz pułapki: auto-pauza bazy).
- Pierwszy test: `GET /` zwraca 200.

📚 [FastAPI – First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/) ·
[Bigger Applications (routery)](https://fastapi.tiangolo.com/tutorial/bigger-applications/)

### 3.2 Konfiguracja – `config.py`
- Jedno miejsce, które czyta zmienne środowiskowe. Reszta kodu pyta `config`, nie `os.environ`.
- Zmienne: `DATABASE_URL` (domyślnie lokalny SQLite, np. plik `spp.db`), `APP_ENV`, `APP_VERSION`,
  `APPLICATIONINSIGHTS_CONNECTION_STRING` (opcjonalna).
- Opcjonalnie: biblioteka `pydantic-settings` zamiast ręcznego `os.getenv`.

### 3.3 Model danych – `models.py`
Dwie tabele: **strefy** i **postoje**.

🧠 **Do przemyślenia**
- Strefa: jakie pola? Nazwa/kod, cena – **za godzinę czy za minutę**? Minimalny i maksymalny czas
  postoju? Czy strefa może być nieaktywna?
- Postój: numer rejestracyjny, strefa (klucz obcy), początek, koniec – czy zapisujesz **koniec**,
  czy **liczbę minut**, czy oba? Kwota. Czy potrzebny status płatności?
- **Pieniądze**: dlaczego `float` to zły pomysł dla kwot? Rozważ grosze jako `int` albo `Decimal`.
- **Czas**: w jakiej strefie czasowej zapisujesz daty? (podpowiedź: UTC w bazie, konwersja przy
  wyświetlaniu). Uwaga – SQLite i SQL Server różnie traktują strefę czasową, patrz pułapki.
- Długości tekstów: SQL Server wymaga podania długości `String(n)` dla kolumn z indeksem.

Technika: styl SQLAlchemy 2.0 – `DeclarativeBase`, `Mapped[...]`, `mapped_column(...)`, `ForeignKey`,
`relationship` (opcjonalnie).

📚 [SQLAlchemy 2.0 ORM Quick Start](https://docs.sqlalchemy.org/en/20/orm/quickstart.html)

### 3.4 Połączenie z bazą – `db.py`
- `create_engine(DATABASE_URL, ...)`:
  - dla **Azure SQL** użyj `poolclass=NullPool` – aplikacja nie trzyma otwartych połączeń, więc baza
    może się automatycznie wstrzymać po 15 min bezczynności (oszczędzasz darmowy limit),
  - dla **SQLite w testach** potrzebujesz `StaticPool` i `connect_args={"check_same_thread": False}`
    (inaczej baza w pamięci „znika” między połączeniami).
- `sessionmaker(...)` i zależność FastAPI `get_session()` z `yield` (otwórz sesję → oddaj → zamknij).
- Tworzenie tabel: na start wystarczy `Base.metadata.create_all(engine)` przy starcie aplikacji
  (zdarzenie `lifespan`). Ambitniej: migracje **Alembic** – dobry temat na pytanie na prezentacji.

📚 [FastAPI – SQL Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/) ·
[FastAPI – Lifespan](https://fastapi.tiangolo.com/advanced/events/)

### 3.5 Dane startowe – `seed.py`
- Funkcja, która przy starcie wstawia kilka stref z cennikiem, **jeśli tabela jest pusta**
  (żeby ponowny start nie dublował danych).

### 3.6 Logika – `services/pricing.py` (najpierw testy!)
Spróbuj podejścia TDD: najpierw w `tests/test_pricing.py` opisz przypadki, potem pisz funkcje.

🧠 **Do przemyślenia** (przypadki testowe do wymyślenia)
- Ile kosztuje X minut w strefie o danej cenie? Jak zaokrąglasz (w górę do grosza? do pełnych 15 min?)
- Co z 0 minut, wartością ujemną, przekroczeniem maksimum strefy? (wyjątek czy wynik z błędem?)
- Jak obliczasz koniec postoju z początku i liczby minut?
- Jak sprawdzasz, czy postój jest **aktywny** w danej chwili? Pomyśl o przekazywaniu „teraz” jako
  parametru – wtedy test nie zależy od zegara.
- Czy kupno nowego postoju, gdy poprzedni jeszcze trwa, ma przedłużać stary?

### 3.7 Schematy – `schemas.py`
- Osobne modele Pydantic na **wejście** (np. `ParkingCreate`: tablica, id strefy, minuty) i **wyjście**
  (np. `ParkingOut` z wyliczoną kwotą i końcem). Model wyjściowy z `model_config = {"from_attributes": True}`,
  żeby dało się go zbudować z obiektu ORM.
- Walidacja w Pydantic: `Field(gt=0, le=...)`, format tablicy (🧠 jaki regex dla polskich tablic?
  czy normalizujesz wielkość liter i spacje?).

📚 [FastAPI – Request Body](https://fastapi.tiangolo.com/tutorial/body/) ·
[Response Model](https://fastapi.tiangolo.com/tutorial/response-model/)

### 3.8 Endpointy
| Endpoint | Plik | Zachowanie |
|---|---|---|
| `GET /products` | `routers/zones.py` | lista stref z cennikiem (wymóg kursu: `/products`) |
| `POST /parkings` | `routers/parkings.py` | kupno postoju: sprawdź strefę (404, gdy brak) → policz w `pricing` → zapisz → **201** |
| `GET /parkings/{tablica}` | `routers/parkings.py` | czy pojazd ma aktywny postój (np. dla kontrolera); 🧠 co zwrócić, gdy nie ma? |

Płatność **symulujesz** (np. postój od razu „opłacony”). Prawdziwa bramka nie jest wymagana.

### 3.9 Logowanie
- W każdym module `logger = logging.getLogger(__name__)`; konfiguracja raz w `main.py`.
- Loguj zdarzenia biznesowe (kupno postoju, brak strefy) na poziomie INFO/WARNING – zobaczysz je
  potem w Application Insights. Nie loguj haseł ani connection stringów.

✅ **Gotowe, gdy**: w `/docs` da się pobrać cennik, kupić postój i sprawdzić tablicę, a dane
przetrwają restart (lokalny plik SQLite).

---

## 4. Testy

- `tests/conftest.py`:
  - fixture tworząca engine SQLite w pamięci (`StaticPool`), tabele i dane startowe,
  - fixture `client`: `TestClient(app)` z **`app.dependency_overrides[get_session]`** podmienionym na
    sesję testową – aplikacja w testach nie dotyka prawdziwej bazy.
- `test_pricing.py` – **testy jednostkowe** (min. 2 wymagane, celuj w 5+). Użyj
  `@pytest.mark.parametrize` dla wielu przypadków cenowych.
- `test_api.py` – testy endpointów: 200/201/404/422.
- Uruchamianie: `uv run pytest --cov=app` (pokrycie), w CI dodatkowo `--junitxml=...` (raport).

📚 [FastAPI – Testing](https://fastapi.tiangolo.com/tutorial/testing/) ·
[Testing Dependencies](https://fastapi.tiangolo.com/advanced/testing-dependencies/) ·
[pytest – parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html)

✅ **Gotowe, gdy**: testy przechodzą lokalnie, pokrycie `app/` sensowne (np. > 80%).

---

## 5. Docker

### 5.1 Dockerfile – wymagania (napisz sam)
- Obraz bazowy `python:3.15-slim`.
- Instalacja zależności przez uv (`uv sync --frozen --no-dev`) – najlepiej w **osobnym etapie**
  (multi-stage), żeby obraz końcowy nie zawierał narzędzi budowania.
- Najpierw kopiuj `pyproject.toml` + `uv.lock`, dopiero potem kod – 🧠 dlaczego to przyspiesza
  kolejne buildy? (cache warstw)
- Użytkownik bez uprawnień roota, `EXPOSE 8000`,
  `CMD` uruchamiające `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- `ARG APP_VERSION` → `ENV APP_VERSION` (CD poda SHA commita).
- `.dockerignore`: `.git`, `.venv`, `.env`, `tests`, cache.
- Opcjonalnie `compose.yaml` do uruchamiania lokalnego z plikiem `.env`.

📚 [uv w Dockerze](https://docs.astral.sh/uv/guides/integration/docker/)

### 5.2 Sterownik do Azure SQL (to jest „hydraulika”, nie logika – zrób wg dokumentacji)
- Rekomendacja: **`pyodbc`** + **Microsoft ODBC Driver 18** zainstalowany w obrazie (apt z repozytorium
  Microsoftu – instrukcja dla Debiana w linku poniżej). Lokalnie i w testach używasz SQLite, więc
  sterownik jest potrzebny tylko w obrazie.
- Format `DATABASE_URL` dla SQLAlchemy:
  `mssql+pyodbc://<user>:<haslo>@<serwer>.database.windows.net:1433/<baza>?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no`
  (hasło ze znakami specjalnymi trzeba zakodować w URL – `urllib.parse.quote_plus`).
- `connect_args={"timeout": 60}` w `create_engine` (sterownik ignoruje `Connection Timeout` w adresie) – bo baza po auto-pauzie budzi się dłuższą chwilę.

📚 [Instalacja ODBC Driver 18 na Linuksie](https://learn.microsoft.com/en-us/sql/connect/odbc/linux-mac/installing-the-microsoft-odbc-driver-for-sql-server) ·
[SQLAlchemy – dialekt MSSQL/pyodbc](https://docs.sqlalchemy.org/en/20/dialects/mssql.html#module-sqlalchemy.dialects.mssql.pyodbc)

✅ **Gotowe, gdy**: `docker build` przechodzi, a `docker run -p 8000:8000 ...` z SQLite działa
w przeglądarce.

---

## 6. CI – GitHub Actions

Plik: `.github/workflows/ci.yml`.

- **Wyzwalacze**: `pull_request` do `main` + `workflow_call` (żeby CD mogło go wywołać) +
  opcjonalnie `workflow_dispatch` (ręczne uruchomienie).
- **Uprawnienia** (`permissions:`): `contents: read`, a dla raportu testów `checks: write`
  i `pull-requests: write`.
- **Job „test”** – kroki:
  1. `actions/checkout`
  2. `astral-sh/setup-uv` (z `enable-cache: true`)
  3. `uv sync --frozen`
  4. `uv run ruff check .` i `uv run ruff format --check .`
  5. `uv run pytest --junitxml=test-results/junit.xml --cov=app --cov-report=xml`
  6. **Raport testów**: akcja `EnricoMi/publish-unit-test-result-action` (komentarz na PR + check)
     albo `dorny/test-reporter` – z `if: always()`, żeby raport był też przy porażce
  7. `actions/upload-artifact` z katalogiem `test-results/`
  8. (opcjonalnie) podsumowanie do `$GITHUB_STEP_SUMMARY`
- **Job „docker”** (`needs: test`): `docker/setup-buildx-action` + `docker/build-push-action`
  z `push: false` – sprawdza tylko, czy obraz się buduje.

Po pierwszym przejściu CI wróć do **rulesetu** (1.3) i dodaj wymagane checki z tego workflow.

📚 [Składnia workflow](https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions) ·
[Reusable workflows](https://docs.github.com/en/actions/sharing-automations/reusing-workflows) ·
[publish-unit-test-result-action](https://github.com/EnricoMi/publish-unit-test-result-action)

✅ **Gotowe, gdy**: na PR widać zielony check, komentarz z wynikami testów i artefakt.

---

## 7. Azure – zakładanie usług (portal)

Kolejność ma znaczenie. Wszystko w **jednym regionie** i **jednej grupie zasobów**.

### 7.1 Start
1. Aktywuj **Azure for Students** (azure.microsoft.com/free/students) i zaloguj się do portal.azure.com.
2. Sprawdź, w jakich regionach wolno tworzyć zasoby: **Policy → Assignments** → szukaj „Allowed
   locations”. Wybierz region z listy (najbliższy, np. Poland Central / Sweden Central / North Europe).

### 7.2 Budżet (zanim cokolwiek utworzysz)
**Cost Management → Budgets → Add**: zakres = subskrypcja, kwota **2 USD**, okres miesięczny,
alerty na **50%** i **100%** (Actual) + e-mail. Budżet nie blokuje usług, ale ostrzeże o pomyłce.

### 7.3 Grupa zasobów
**Resource groups → Create** → `rg-spp-system`, wybrany region.

### 7.4 Azure SQL Database (darmowa)
**Azure SQL → Create → SQL databases (Single database)** – na górze kliknij baner
**„Apply offer”** (darmowa oferta).
- **Server → Create new**: nazwa np. `sql-spp-<twoje-inicjały>`, ten sam region,
  uwierzytelnianie *SQL authentication* (login + silne hasło – zapisz je, trafi do GitHub Secrets).
- **Behavior when free limit reached** → **Auto-pause the database until next month** ⚠️ (to jest
  Twój bezpiecznik kosztów – drugiej opcji nie da się potem cofnąć).
- **Networking**: *Public endpoint*; *Allow Azure services and resources to access this server* = **Yes**;
  *Add current client IP address* = **Yes** (żeby połączyć się z domu, np. z VS Code / Azure Data Studio).
- **Backup storage redundancy**: Locally-redundant.
- Po utworzeniu: **Connection strings → ODBC** – stąd złożysz `DATABASE_URL`.
- Uwaga: region pierwszej darmowej bazy jest „przyklejony” do subskrypcji na zawsze.

Bonus do nauki (dobre na pytania na prezentacji): w **Query editor** utwórz osobnego użytkownika
bazy dla aplikacji z rolami `db_datareader`, `db_datawriter`, `db_ddladmin` zamiast używać admina.

### 7.5 Monitoring
1. **Log Analytics workspaces → Create** → `log-spp-system`.
   Potem w workspace: **Usage and estimated costs → Daily cap → ON, 0,1 GB/dzień**.
2. **Application Insights → Create** → `appi-spp-system`, *Resource mode: Workspace-based*,
   workspace z punktu 1. Skopiuj **Connection String** (Overview) – trafi do GitHub Secrets.

### 7.6 App Service (F1)
**App Services → Create → Web App**:
- Nazwa globalnie unikalna, np. `spp-system-<inicjały>` → adres `https://<nazwa>.azurewebsites.net`.
- **Publish: Container**, **OS: Linux**, region jak wyżej.
- **Pricing plan → Create new → Free F1** (sprawdź, że cena = 0).
- **Container**: na start zostaw obraz przykładowy (quickstart) – właściwy obraz podmieni CD.
- **Monitoring**: możesz od razu wskazać Application Insights z 7.5.

Po utworzeniu, w aplikacji:
- **Settings → Environment variables**: `WEBSITES_PORT=8000` (port, na którym słucha Twój kontener).
  Pozostałe zmienne (`DATABASE_URL`, connection string App Insights) ustawi **CD z GitHub Secrets**.
- **Settings → Configuration**: *HTTPS Only* = On, *FTP state* = Disabled, *Minimum TLS* = 1.2.
- **Monitoring → App Service logs**: *Application logging* = File System (logi kontenera w Log stream).

### 7.7 Tożsamość dla GitHub Actions (logowanie bez hasła – OIDC)
1. **Managed Identities → Create** → `id-spp-github` w `rg-spp-system`.
2. W tożsamości: **Settings → Federated credentials → Add credential**:
   scenariusz **GitHub Actions deploying Azure resources**, Organization `jotazet`,
   Repository `ideis.spp-system`, Entity **Environment**, nazwa `production`.
3. Wróć do **Web App → Access control (IAM) → Add role assignment** → rola **Website Contributor** →
   *Assign access to: Managed identity* → `id-spp-github`.
   (Uprawnienia tylko do tej jednej aplikacji – zasada najmniejszych uprawnień.)
4. Zanotuj: **Client ID** tożsamości (Overview), **Tenant ID** i **Subscription ID**
   (Subscriptions → Twoja subskrypcja).

📚 [OIDC: GitHub → Azure](https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure-openid-connect) ·
[Azure SQL free offer](https://learn.microsoft.com/en-us/azure/azure-sql/database/free-offer)

✅ **Gotowe, gdy**: wszystkie zasoby są w `rg-spp-system`, a **Cost analysis** pokazuje 0.

---

## 8. GitHub – ustawienia pod wdrożenie

1. **Settings → Environments → New environment** → `production`:
   - *Deployment branches*: tylko `main`,
   - opcjonalnie *Required reviewers* = Ty (ręczne zatwierdzenie wdrożenia – efektowne na demo).
2. W środowisku `production` → **Environment secrets**:
   | Nazwa | Wartość |
   |---|---|
   | `AZURE_CLIENT_ID` | Client ID tożsamości z 7.7 |
   | `AZURE_TENANT_ID` | Tenant ID |
   | `AZURE_SUBSCRIPTION_ID` | Subscription ID |
   | `DATABASE_URL` | connection string z 7.4 w formacie SQLAlchemy (5.2) |
   | `APPLICATIONINSIGHTS_CONNECTION_STRING` | z 7.5 |
3. **Environment variables** (nie sekrety): `AZURE_WEBAPP_NAME` = nazwa web app.
4. Po pierwszym pushu obrazu (etap 9): profil → **Packages** → `ideis.spp-system` →
   **Package settings → Change visibility → Public** (App Service pobiera obraz anonimowo,
   dzięki temu nie płacisz za Azure Container Registry).
5. Opcjonalnie: **Settings → Code security → Dependabot** – aktualizacje zależności i akcji.

---

## 9. CD – automatyczne wdrożenie

Plik: `.github/workflows/cd.yml`, wyzwalacz: `push` do `main` (+ `workflow_dispatch`).

| Job | `needs` | Co robi | Ważne |
|---|---|---|---|
| `ci` | – | `uses: ./.github/workflows/ci.yml` | nie duplikujesz kroków testów |
| `build-and-push` | `ci` | logowanie do GHCR (`docker/login-action`, hasło = `GITHUB_TOKEN`), build + push z tagami `:<sha>` i `:latest`, `build-args: APP_VERSION=<sha>` | `permissions: packages: write`; nazwa obrazu małymi literami |
| `deploy` | `build-and-push` | `azure/login` (OIDC) → ustawienie zmiennych aplikacji z sekretów → `azure/webapps-deploy` z `images: ghcr.io/...:<sha>` → smoke test | `environment: production`, `permissions: id-token: write` |

Wskazówki do joba `deploy`:
- Zmienne aplikacji z sekretów ustawisz poleceniem `az webapp config appsettings set` (krok `run:`
  po `azure/login`). Sekrety przekazuj przez `env:` kroku, nie wklejaj ich w treść polecenia.
- Wdrażaj obraz z tagiem **SHA**, nie `latest` – 🧠 dlaczego to ułatwia wycofanie złej wersji?
- Smoke test: `curl` na `/health` w pętli z przerwami (F1 i kontener startują dłużej przy
  pierwszym żądaniu). Adres aplikacji jest w outpucie `webapp-url` akcji deploy.
- `environment: { name: production, url: ... }` → link do aplikacji pojawi się w GitHubie.

📚 [azure/login](https://github.com/Azure/login) · [azure/webapps-deploy](https://github.com/Azure/webapps-deploy) ·
[Publikowanie do GHCR](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions)

✅ **Gotowe, gdy**: merge PR → CD zielone → `https://<nazwa>.azurewebsites.net/docs` działa
i pokazuje dane z Azure SQL.

---

## 10. Monitoring i logi

- Kod: w `main.py`, **tylko gdy** ustawiony jest `APPLICATIONINSIGHTS_CONNECTION_STRING`, wywołaj
  `configure_azure_monitor(...)` z pakietu `azure-monitor-opentelemetry` i zinstrumentuj aplikację
  FastAPI. Lokalnie i w testach bez connection stringa monitoring ma być wyłączony.
- Oszczędność limitu: parametr próbkowania (`sampling_ratio`) – przy ćwiczeniu nie jest konieczny,
  dzienny limit i tak chroni koszty.
- Co pokazać w portalu: **Live metrics**, **Failures** (np. wywołaj 404), **Performance**,
  **Logs** (zapytania KQL na tabelach `requests` i `traces`), **Log stream** w App Service.
- 🧠 Napisz sam 2 zapytania KQL: liczba żądań na endpoint w ostatniej godzinie; lista Twoich logów
  o kupnie postoju.

📚 [Application Insights + OpenTelemetry (Python)](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable?tabs=python)

✅ **Gotowe, gdy**: po kilku żądaniach na wdrożonej aplikacji widzisz je w Application Insights.

---

## 11. Prezentacja

**Scenariusz demo (ok. 5 min)**
1. Tablica GitHub Projects → issue → powiązany PR (`Closes #…`) → raport testów w komentarzu.
2. Merge → zakładka Actions: CI → build → deploy → smoke test.
3. Aplikacja na żywo (`/docs`): cennik (`/products`), kupno postoju, sprawdzenie tablicy.
4. Application Insights: żądania, logi, zapytanie KQL.
5. Sekrety: środowisko `production` w GitHubie (nazwy sekretów, nie wartości), OIDC zamiast hasła.
6. Koszty: Cost analysis = 0, budżet, auto-pauza bazy, dzienny limit logów.

**Pytania, na które warto mieć odpowiedź**
- Jak GitHub loguje się do Azure bez hasła? (OIDC, federated credential, managed identity)
- Jak hasło do bazy trafia do aplikacji i gdzie jest przechowywane?
- Co się stanie, gdy skończy się darmowy limit bazy? A kredyt 100 USD?
- Dlaczego `NullPool`? Dlaczego `/health` nie odpytuje bazy?
- Jakie są ograniczenia planu F1 i co byś zmienił w produkcji?
- Jak wycofać złe wdrożenie? (ponowny deploy obrazu z poprzednim SHA)
- Czym się różni test jednostkowy od testu endpointu w Twoim projekcie?

---

## 12. Pułapki – przeczytaj zanim utkniesz

| Objaw | Przyczyna / rozwiązanie |
|---|---|
| Aplikacja na Azure nie odpowiada, w logach „didn't respond to HTTP pings on port 80” | brak `WEBSITES_PORT=8000` |
| Pierwsze żądanie po przerwie trwa 30+ s | F1 usypia aplikację, a baza auto-pauzuje się – to normalne; dłuższy timeout połączenia |
| Darmowy limit bazy szybko znika | otwarte połączenia blokują auto-pauzę → `NullPool`; nie pinguj bazy w `/health` ani zewnętrznymi „uptime monitorami” |
| Testy przechodzą lokalnie, a na Azure SQL błąd typów | różnice SQLite vs SQL Server: długość `String(n)`, strefy czasowe w `DateTime` – trzymaj UTC |
| `docker pull` na App Service: unauthorized | pakiet GHCR nie jest publiczny (8.4) |
| `azure/login`: „No matching federated identity record” | nazwa środowiska / repo w federated credential nie zgadza się z workflow (`environment: production`) |
| Deploy: AuthorizationFailed | brak roli Website Contributor dla tożsamości na web app |
| Hasło do bazy z `@` lub `#` psuje URL | zakoduj je `quote_plus` przed wstawieniem do `DATABASE_URL` |
| Sekret widoczny w logach Actions | przekazuj sekrety przez `env:`, nie wypisuj ich `echo` |
| `uv add` / `docker build` kompiluje pakiet i wywala się na braku kompilatora | Python 3.15 jest świeży – nie każda biblioteka ma już gotowe paczki (wheels) dla 3.15; sprawdź nowszą wersję pakietu albo zejdź na 3.14 w `.python-version`, `requires-python` i obrazie Dockera |
