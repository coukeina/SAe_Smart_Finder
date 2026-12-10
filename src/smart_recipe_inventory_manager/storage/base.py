import logging
from typing import Any

import psycopg

from ..config import settings

logger = logging.getLogger(__name__)


def get_connection() -> psycopg.Connection[Any]:
    if settings.database_url:
        return psycopg.connect(settings.database_url)

    return psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password,
    )


def log_database_error(operation: str, error: psycopg.Error) -> None:
    logger.error(
        "Erreur PostgreSQL pendant %s (host=%s, port=%s) : %s",
        operation,
        settings.db_host,
        settings.db_port,
        error,
        exc_info=(type(error), error, error.__traceback__),
    )
