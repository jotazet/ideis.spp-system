"""Konfiguracja aplikacji czytana ze zmiennych środowiskowych i pliku .env."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    """Ustawienia aplikacji; każde pole to zmienna środowiskowa o tej samej nazwie."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    app_version: str = "dev"

    # Baza danych: puste DB_HOST = lokalny SQLite, puste DB_USER = tożsamość aplikacji
    db_host: str | None = None
    db_port: int = 1433
    db_name: str | None = None
    db_user: str | None = None
    db_password: SecretStr | None = None
    sqlite_path: str = "spp.db"

    applicationinsights_connection_string: SecretStr | None = None

    @property
    def database_url(self) -> URL:
        """Adres bazy: lokalny SQLite, gdy brak DB_HOST, w przeciwnym razie Azure SQL."""
        if not self.db_host:
            return URL.create("sqlite", database=self.sqlite_path)
        query = {
            "driver": "ODBC Driver 18 for SQL Server",
            "Encrypt": "yes",
            "TrustServerCertificate": "no",
            "Connection Timeout": "60",
        }
        if not self.db_user:
            # Bez hasła: aplikacja loguje się tożsamością App Service (managed identity).
            # Klucz małymi literami – inaczej SQLAlchemy dokłada Trusted_Connection=Yes
            query["authentication"] = "ActiveDirectoryMsi"
        return URL.create(
            "mssql+pyodbc",
            username=self.db_user,
            password=self.db_password.get_secret_value() if self.db_password else None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query=query,
        )


settings = Settings()
