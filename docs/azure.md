# Azure – co zostało założone i jak

Dziennik konfiguracji Azure dla issue #6. Każdy krok ma polecenie i krótki opis, żeby dało się
to powtórzyć albo zrozumieć, skąd się wziął dany zasób.

## Podsumowanie

| Zasób | Nazwa | Region | Plan / koszt |
|---|---|---|---|
| Grupa zasobów | `ideis.spp-system` | Poland Central (tylko metadane grupy) | – |
| Budżet (cała subskrypcja) | `budget-spp-system` | – | 2 EUR / mies., alerty 50% i 100% |
| Serwer SQL | `sql-spp-system-26da39` | **France Central** | – (logowanie tylko przez Entra ID) |
| Baza SQL | `sqldb-spp-system` | **France Central** | free offer, serverless, auto-pause po limicie |
| Log Analytics | `log-spp-system` | Belgium Central | PerGB2018, limit 0,1 GB/dzień, retencja 30 dni |
| Application Insights | `appi-spp-system` | Belgium Central | dane w Log Analytics |
| Plan App Service | `asp-spp-system` | Belgium Central | **F1 Free**, Linux |
| Aplikacja | `app-spp-system` | Belgium Central | kontener z `ghcr.io` |
| Tożsamość dla GitHub Actions | `id-spp-github` | Belgium Central | – |

Adres aplikacji: <https://app-spp-system.azurewebsites.net>

### Dlaczego dwa regiony

Konto Azure for Students pozwala tylko na: `francecentral`, `germanywestcentral`, `denmarkeast`,
`belgiumcentral`, `italynorth` (polityka *Allowed resource deployment regions*). W praktyce:

| Region | Azure SQL free offer | App Service F1 |
|---|---|---|
| Germany West Central | ❌ region nie przyjmuje nowych serwerów SQL | ❌ limit F1 = 0 |
| France Central | ✅ | ❌ limit F1 = 0 |
| Belgium Central | ❌ free offer niedostępny | ✅ |
| Italy North | ❌ subskrypcje zablokowane | – |

Nie ma regionu, w którym działają oba darmowe plany, więc baza jest w France Central, a reszta
w Belgium Central. Opóźnienie między nimi to kilka ms, a ruch jest pomijalny.

---

## Krok 0. Azure CLI

```bash
uv tool install --python 3.13 azure-cli   # instalacja bez sudo, do ~/.local/bin/az
az login                                  # logowanie w przeglądarce, wybór subskrypcji
az account show -o table                  # na jakiej subskrypcji pracujemy
```

`az` jest zainstalowane jako narzędzie uv (osobne środowisko z Pythonem 3.13, niezależne od
projektu). Aktualizacja: `uv tool upgrade azure-cli`, usunięcie: `uv tool uninstall azure-cli`.

Rozszerzenia `az` (np. `application-insights`) nie instalują się w tym środowisku (brak pip),
dlatego Application Insights jest zakładany ogólnym `az resource create`.

## Krok 1. Dozwolone regiony i dostawcy zasobów

```bash
# Jakie regiony pozwala polityka subskrypcji
az policy assignment list --query "[].{name:displayName, params:parameters}" -o json

# Rejestracja dostawców usług (jednorazowo na subskrypcji, bezpłatne)
for p in Microsoft.Web Microsoft.Sql Microsoft.OperationalInsights Microsoft.Insights \
         Microsoft.ManagedIdentity Microsoft.AlertsManagement; do
  az provider register -n $p --wait
done
```

Bez rejestracji dostawcy (np. `Microsoft.Web`) nie da się założyć jego zasobów (App Service).

## Krok 2. Grupa zasobów i budżet

```bash
az group create -n ideis.spp-system -l polandcentral   # grupa założona wcześniej w portalu
```

Grupa zasobów to „folder” na wszystkie zasoby projektu – usunięcie jej usuwa wszystko naraz:
`az group delete -n ideis.spp-system`.

Budżet jest na całej subskrypcji (łapie każdy koszt, nie tylko z tej grupy). `az consumption
budget create` nie obsługuje powiadomień, więc budżet jest zakładany przez REST API:

```bash
SUB=$(az account show --query id -o tsv)
az rest -m put \
  --url "https://management.azure.com/subscriptions/$SUB/providers/Microsoft.Consumption/budgets/budget-spp-system?api-version=2023-05-01" \
  --body @budget.json
```

`budget.json` (adres e-mail = konto, którym jesteś zalogowany):

```json
{
  "properties": {
    "category": "Cost",
    "amount": 2,
    "timeGrain": "Monthly",
    "timePeriod": { "startDate": "2026-12-01T00:00:00Z", "endDate": "2028-12-01T00:00:00Z" },
    "notifications": {
      "actual50":    { "enabled": true, "operator": "GreaterThanOrEqualTo", "threshold": 50,  "thresholdType": "Actual",     "contactEmails": ["<twój e-mail>"] },
      "actual100":   { "enabled": true, "operator": "GreaterThanOrEqualTo", "threshold": 100, "thresholdType": "Actual",     "contactEmails": ["<twój e-mail>"] },
      "forecast100": { "enabled": true, "operator": "GreaterThanOrEqualTo", "threshold": 100, "thresholdType": "Forecasted", "contactEmails": ["<twój e-mail>"] }
    }
  }
}
```

- `actual50` / `actual100` – mail, gdy faktyczne koszty w miesiącu przekroczą 1 EUR / 2 EUR,
- `forecast100` – mail, gdy prognoza na koniec miesiąca przekroczy 2 EUR (ostrzeżenie z wyprzedzeniem).

Budżet **tylko powiadamia**, niczego nie wyłącza.

Podgląd: Portal → *Cost Management* → *Budgets*.

## Krok 3. Azure SQL – serwer i darmowa baza

```bash
OID=$(az ad signed-in-user show --query id -o tsv)
UPN=$(az ad signed-in-user show --query userPrincipalName -o tsv)

az sql server create -g ideis.spp-system -n sql-spp-system-26da39 -l francecentral \
  --enable-ad-only-auth \
  --external-admin-principal-type User --external-admin-name "$UPN" --external-admin-sid "$OID" \
  --minimal-tls-version 1.2

az sql db create -g ideis.spp-system -s sql-spp-system-26da39 -n sqldb-spp-system \
  -e GeneralPurpose -f Gen5 -c 2 --compute-model Serverless \
  --use-free-limit --free-limit-exhaustion-behavior AutoPause \
  --backup-storage-redundancy Local

az sql server firewall-rule create -g ideis.spp-system -s sql-spp-system-26da39 \
  -n AllowAzureServices --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0
```

- **Serwer bez hasła administratora** (`--enable-ad-only-auth`): administratorem jest Twoje konto
  Microsoft Entra ID, logowanie tylko przez Entra. Nie ma hasła SQL, które mogłoby wyciec.
- **Free offer** (`--use-free-limit`): 100 000 vCore-sekund i 32 GB miesięcznie za darmo.
  `AutoPause` = po wyczerpaniu limitu baza się **wstrzymuje** do następnego miesiąca zamiast
  naliczać opłaty.
- **Serverless**: baza sama się usypia przy braku ruchu (po 60 min) – pierwsze zapytanie po
  przerwie trwa kilkanaście sekund dłużej.
- **Firewall `0.0.0.0`**: specjalna reguła „zezwól usługom Azure” – App Service może się połączyć.
  Z Twojego komputera połączenie wymaga osobnej reguły z Twoim IP:
  `az sql server firewall-rule create ... -n moj-komputer --start-ip-address <IP> --end-ip-address <IP>`.

Zużycie limitu: Portal → baza `sqldb-spp-system` → *Overview* → „Free amount remaining”.

## Krok 4. Log Analytics i Application Insights

```bash
az monitor log-analytics workspace create -g ideis.spp-system -n log-spp-system -l belgiumcentral \
  --sku PerGB2018 --retention-time 30 --quota 0.1

WS=$(az monitor log-analytics workspace show -g ideis.spp-system -n log-spp-system --query id -o tsv)
az resource create -g ideis.spp-system -n appi-spp-system \
  --resource-type Microsoft.Insights/components --api-version 2020-02-02 --is-full-object \
  --properties "{\"location\":\"belgiumcentral\",\"kind\":\"web\",\"properties\":{\"Application_Type\":\"web\",\"WorkspaceResourceId\":\"$WS\",\"IngestionMode\":\"LogAnalytics\"}}"
```

- **Log Analytics** to magazyn logów. `--quota 0.1` = po 0,1 GB danych w ciągu doby zbieranie
  się zatrzymuje do następnego dnia (darmowe jest 5 GB/mies., więc limit trzyma nas daleko od opłat).
- **Application Insights** to monitoring aplikacji (żądania, błędy, czasy odpowiedzi); dane
  zapisuje do Log Analytics. Aplikacja wysyła je, gdy ma ustawione
  `APPLICATIONINSIGHTS_CONNECTION_STRING` (obsługa w kodzie to issue #9).

## Krok 5. App Service – plan F1 i aplikacja z kontenerem

```bash
az appservice plan create -g ideis.spp-system -n asp-spp-system -l belgiumcentral --is-linux --sku F1

az webapp create -g ideis.spp-system -p asp-spp-system -n app-spp-system \
  --container-image-name ghcr.io/jotazet/ideis.spp-system:latest --https-only true

CS=$(az resource show -g ideis.spp-system -n appi-spp-system \
  --resource-type Microsoft.Insights/components --query properties.ConnectionString -o tsv)
az webapp config appsettings set -g ideis.spp-system -n app-spp-system \
  --settings WEBSITES_PORT=8000 APP_ENV=production APPLICATIONINSIGHTS_CONNECTION_STRING="$CS"

az webapp config set -g ideis.spp-system -n app-spp-system \
  --min-tls-version 1.2 --ftps-state Disabled

az webapp log config -g ideis.spp-system -n app-spp-system --docker-container-logging filesystem

az webapp identity assign -g ideis.spp-system -n app-spp-system
```

- **Plan** = maszyna, na której działa aplikacja. F1 jest darmowy: 60 min CPU dziennie, 1 GB RAM,
  aplikacja usypia się bez ruchu (pierwsze wejście po przerwie trwa dłużej).
- **Obraz** `ghcr.io/jotazet/ideis.spp-system:latest` – wypycha go CD (krok 9). Przed
  pierwszym wdrożeniem aplikacja nie wystartuje, bo obrazu jeszcze nie ma.
- **`WEBSITES_PORT=8000`** – na tym porcie nasłuchuje uvicorn w kontenerze.
- **`APP_ENV=production`** – widoczne w `GET /`.
- **HTTPS only, TLS ≥ 1.2, FTPS wyłączone** – bez nieszyfrowanego ruchu i bez wgrywania plików przez FTP.
- **Logi kontenera** zapisywane w systemie plików App Service.
- **Tożsamość aplikacji (system-assigned)** – aplikacja loguje się nią do Azure SQL bez hasła
  (krok 7).

Bazę podpinamy w kroku 7.

## Krok 6. Tożsamość dla GitHub Actions (bez haseł)

```bash
az identity create -g ideis.spp-system -n id-spp-github -l belgiumcentral

az identity federated-credential create -g ideis.spp-system --identity-name id-spp-github \
  -n github-production \
  --issuer https://token.actions.githubusercontent.com \
  --subject "repo:jotazet@184491845/ideis.spp-system@1498142206:environment:production" \
  --audiences api://AzureADTokenExchange

PID=$(az identity show -g ideis.spp-system -n id-spp-github --query principalId -o tsv)
APPID=$(az webapp show -g ideis.spp-system -n app-spp-system --query id -o tsv)
az role assignment create --assignee-object-id $PID --assignee-principal-type ServicePrincipal \
  --role "Website Contributor" --scope "$APPID"
```

- **Managed identity** `id-spp-github` – „konto” w Azure, którym będzie się logować GitHub Actions.
- **Federated credential** – Azure ufa tokenom wystawionym przez GitHub, ale **tylko** dla
  repozytorium `jotazet/ideis.spp-system` i **tylko** dla jobów w environment `production`.
  Nie ma żadnego hasła ani klucza do przechowywania.
  Liczby w `--subject` to stałe ID konta i repozytorium. Bez nich logowanie kończy się błędem
  `AADSTS700213`. Aktualny początek nazwy pokazuje
  `gh api repos/jotazet/ideis.spp-system/actions/oidc/customization/sub`.
- **Rola Website Contributor** tylko na **tej jednej aplikacji** – GitHub może ją wdrażać
  i restartować, ale nie ma dostępu do bazy, budżetu ani innych zasobów.

## Krok 7. Logowanie aplikacji do bazy (bez hasła)

Adres bazy w ustawieniach aplikacji. `DB_USER` i `DB_PASSWORD` zostają puste – wtedy
`app/config.py` łączy się z `Authentication=ActiveDirectoryMsi`, czyli tożsamością aplikacji:

```bash
az webapp config appsettings set -g ideis.spp-system -n app-spp-system \
  --settings DB_HOST=sql-spp-system-26da39.database.windows.net DB_NAME=sqldb-spp-system
```

Baza musi jeszcze znać tę tożsamość. Portal → baza `sqldb-spp-system` → *Query editor* →
logowanie przez Microsoft Entra (konto administratora serwera). Gdy portal zgłosi blokadę
firewalla, trzeba dodać regułę dla swojego IP. Potem:

```sql
CREATE USER [app-spp-system] FROM EXTERNAL PROVIDER;
ALTER ROLE db_datareader ADD MEMBER [app-spp-system];
ALTER ROLE db_datawriter ADD MEMBER [app-spp-system];
ALTER ROLE db_ddladmin ADD MEMBER [app-spp-system];
```

- `db_datareader` / `db_datawriter` – odczyt i zapis danych,
- `db_ddladmin` – aplikacja przy starcie sama tworzy brakujące tabele.

Po usunięciu i ponownym założeniu aplikacji tożsamość jest nowa: trzeba wykonać
`DROP USER [app-spp-system]` i powtórzyć polecenia.

## Krok 8. GitHub – environment `production`

Settings → Environments → `production`, wdrażać można **tylko z gałęzi `main`**. Wartości są
w environment, więc widzą je tylko joby, które go używają:

```bash
gh secret set AZURE_CLIENT_ID --env production \
  --body "$(az identity show -g ideis.spp-system -n id-spp-github --query clientId -o tsv)"
gh secret set AZURE_TENANT_ID --env production --body "$(az account show --query tenantId -o tsv)"
gh secret set AZURE_SUBSCRIPTION_ID --env production --body "$(az account show --query id -o tsv)"
gh variable set AZURE_WEBAPP_NAME --env production --body app-spp-system
```

W GitHubie nie ma `DATABASE_URL` (baza nie ma hasła) ani `APPLICATIONINSIGHTS_CONNECTION_STRING`
(jest w ustawieniach aplikacji w Azure, a wdrożenie go nie potrzebuje).

## Krok 9. Automatyczne wdrożenie (CD)

`.github/workflows/cd.yml` uruchamia się po każdym merge do `main` (albo ręcznie z zakładki
Actions):

1. **CI** – te same testy, lint i build co na PR,
2. **Obraz w ghcr.io** – build i push z dwoma tagami: SHA commita i `latest`,
3. **Wdrożenie na Azure** (environment `production`):
   - sprawdza, czy obraz da się pobrać bez logowania,
   - loguje się do Azure przez OIDC, bez hasła,
   - ustawia w aplikacji obraz z tagiem SHA,
   - czeka do 10 minut, aż `/health` i `/products` zwrócą 200, a `GET /` pokaże wersję = SHA.

**Pierwsze wdrożenie.** Nowa paczka w `ghcr.io` może być prywatna. Wtedy job zatrzyma się na
pierwszym kroku. Trzeba ją raz upublicznić: GitHub → profil → *Packages* → `ideis.spp-system` →
*Package settings* → *Change visibility* → *Public*, a potem w przebiegu kliknąć
*Re-run failed jobs*.

**Powrót do starszej wersji:**

```bash
az webapp config container set -g ideis.spp-system -n app-spp-system \
  --container-image-name ghcr.io/jotazet/ideis.spp-system:<SHA commita>
```

---

## Przydatne polecenia na co dzień

```bash
# Lista zasobów projektu
az resource list -g ideis.spp-system -o table

# Logi kontenera na żywo
az webapp log tail -g ideis.spp-system -n app-spp-system

# Restart aplikacji
az webapp restart -g ideis.spp-system -n app-spp-system

# Ustawienia aplikacji (zmienne środowiskowe)
az webapp config appsettings list -g ideis.spp-system -n app-spp-system -o table

# Stan bazy (Online / Paused)
az sql db show -g ideis.spp-system -s sql-spp-system-26da39 -n sqldb-spp-system --query status -o tsv

# Koszty: Portal → Cost Management → Cost analysis (dane pojawiają się z opóźnieniem ok. 24 h)
```

## Otwarte sprawy

- **Koszty** – sprawdzone 2026-12-28: 0 EUR od początku miesiąca (App Service i SQL Database).
