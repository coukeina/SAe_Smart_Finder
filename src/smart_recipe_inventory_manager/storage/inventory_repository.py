from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .base import get_connection, log_database_error


class InventoryRepositoryError(RuntimeError):
    """Raised when inventory data cannot be persisted or retrieved."""


def _normalize_name(name: str) -> str:
    return " ".join(name.strip().casefold().split())


def save_inventory(ingredients: Sequence[dict[str, Any]], user_id: int) -> int:
    if not ingredients:
        return 0

    upsert_ingredient_query = """
		INSERT INTO ingredients (name, normalized_name)
		VALUES (%s, %s)
		ON CONFLICT (normalized_name) DO UPDATE SET name = EXCLUDED.name
		RETURNING id
	"""
    upsert_inventory_query = """
        INSERT INTO inventory (
            ingredient_id, user_id, quantity, unit, maturity, confidence,
            expiration_date, date_type, storage_location, opened, opened_at,
            needs_confirmation
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, FALSE)
        ON CONFLICT (user_id, ingredient_id) DO UPDATE SET
            quantity = EXCLUDED.quantity,
            unit = EXCLUDED.unit,
            maturity = EXCLUDED.maturity,
            confidence = EXCLUDED.confidence,
            expiration_date = EXCLUDED.expiration_date,
            date_type = EXCLUDED.date_type,
            storage_location = EXCLUDED.storage_location,
            opened = EXCLUDED.opened,
            opened_at = EXCLUDED.opened_at,
            needs_confirmation = FALSE,
            created_at = NOW()
    """

    try:
        with get_connection() as connection, connection.cursor() as cursor:
            for ingredient in ingredients:
                name = ingredient["name"].strip()
                cursor.execute(
                    upsert_ingredient_query,
                    (name, _normalize_name(name)),
                )
                ingredient_id = cursor.fetchone()[0]
                cursor.execute(
                    upsert_inventory_query,
                    (
                        ingredient_id,
                        user_id,
                        ingredient.get("quantity"),
                        ingredient.get("unit"),
                        ingredient.get("maturity"),
                        ingredient.get("confidence"),
                        ingredient.get("expiration_date"),
                        ingredient.get("date_type"),
                        ingredient.get("storage_location"),
                        ingredient.get("opened"),
                        ingredient.get("opened_at"),
                    ),
                )
    except psycopg.Error as exc:
        log_database_error("l'enregistrement de l'inventaire", exc)
        raise InventoryRepositoryError(
            "Impossible d'enregistrer l'inventaire dans PostgreSQL."
        ) from exc

    return len(ingredients)


def list_inventory(user_id: int) -> list[dict[str, Any]]:
    query = """
		SELECT
			i.name,
			inv.quantity,
			inv.unit,
			inv.maturity,
			inv.confidence,
            inv.expiration_date,
            inv.date_type,
            inv.storage_location,
            inv.opened,
            inv.opened_at,
			inv.needs_confirmation,
			inv.created_at
		FROM inventory AS inv
		JOIN ingredients AS i ON i.id = inv.ingredient_id
		WHERE inv.user_id = %s
		ORDER BY i.normalized_name
	"""

    try:
        with (
            get_connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(query, (user_id,))
            return [dict(row) for row in cursor.fetchall()]
    except psycopg.Error as exc:
        log_database_error("la lecture de l'inventaire", exc)
        raise InventoryRepositoryError(
            "Impossible de lire l'inventaire dans PostgreSQL."
        ) from exc
