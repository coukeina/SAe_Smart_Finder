from pathlib import Path

import psycopg

from .base import get_connection, log_database_error

AUTH_MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "database"
    / "migrations"
    / "001_auth_users.sql"
)


class DatabaseMigrationError(RuntimeError):
    """Raised when a database migration cannot be applied."""


def apply_auth_migration() -> None:
    try:
        migration = AUTH_MIGRATION_PATH.read_text(encoding="utf-8")
        with get_connection() as connection:
            connection.execute(migration, prepare=False)
    except OSError as exc:
        raise DatabaseMigrationError(
            "Impossible de lire la migration d'authentification."
        ) from exc
    except psycopg.Error as exc:
        log_database_error("la migration d'authentification", exc)
        raise DatabaseMigrationError(
            "Impossible de mettre à jour le schéma PostgreSQL."
        ) from exc
