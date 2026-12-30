"""Testy adresu bazy danych budowanego z ustawień."""

from sqlalchemy.dialects.mssql.pyodbc import MSDialect_pyodbc

from app.config import Settings
from app.db import _engine_options


def odbc_string(**values) -> str:
    """Tekst połączenia ODBC, który SQLAlchemy przekaże sterownikowi."""
    settings = Settings(
        _env_file=None, db_host="serwer.database.windows.net", db_name="baza", **values
    )
    args, _ = MSDialect_pyodbc().create_connect_args(settings.database_url)
    return args[0]


def test_no_db_host_uses_sqlite():
    settings = Settings(_env_file=None, db_host=None, sqlite_path="test.db")

    assert settings.database_url.render_as_string() == "sqlite:///test.db"


def test_no_db_user_uses_managed_identity():
    result = odbc_string(db_user=None, db_password=None)

    assert "Authentication=ActiveDirectoryMsi" in result
    assert "Encrypt=yes" in result
    # wyklucza się z logowaniem przez tożsamość
    assert "Trusted_Connection" not in result
    assert "UID=" not in result
    assert "PWD=" not in result


def test_db_user_uses_password():
    result = odbc_string(db_user="login", db_password="haslo-testowe")

    assert "UID=login" in result
    assert "PWD=haslo-testowe" in result
    assert "Authentication=" not in result


def test_azure_sql_waits_for_paused_database():
    settings = Settings(
        _env_file=None, db_host="serwer.database.windows.net", db_name="baza"
    )

    options = _engine_options(settings.database_url)

    assert options["connect_args"] == {"timeout": 60}
