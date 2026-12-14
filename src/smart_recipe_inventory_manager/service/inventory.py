import math
from collections.abc import Mapping
from typing import Any
from datetime import date
from typing import Literal

from pydantic import ValidationError

from ..storage.inventory_repository import list_inventory, save_inventory
from .models import DetectedIngredient


class InventoryInputError(ValueError):
    """Raised when the edited ingredient rows cannot be confirmed."""

class InventoryIngredient(DetectedIngredient):
    expiration_date: date | None = None
    date_type: Literal["DLC", "DDM"] | None = None
    storage_location: Literal["frigo", "congelateur", "placard"] | None = None
    opened: bool | None = None
    opened_at: date | None = None


def _is_blank(value: Any) -> bool:
    return (
        value is None
        or (isinstance(value, str) and not value.strip())
        or (isinstance(value, float) and math.isnan(value))
    )


def _parse_ingredient_rows(
    rows: list[list[Any]] | None,
    manual_metadata: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if rows is None:
        raise InventoryInputError("Aucun ingrédient à confirmer.")

    ingredients: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, (list, tuple)):
            raise InventoryInputError(f"La ligne {index} de l'inventaire est invalide.")
        if all(_is_blank(value) for value in row):
            continue
        if len(row) < 3:
            raise InventoryInputError(
                f"La ligne {index} doit contenir un nom, une quantité et une maturité."
            )

        quantity = row[1]
        maturity = row[2]
        payload = {
            "name": row[0],
            "quantity": None if _is_blank(quantity) else quantity,
            "maturity": None if _is_blank(maturity) else maturity,
            "expiration_date": None
            if len(row) <= 4 or _is_blank(row[4])
            else row[4],
            "date_type": None
            if len(row) <= 5 or _is_blank(row[5])
            else row[5],
            "storage_location": None
            if len(row) <= 6 or _is_blank(row[6])
            else row[6],
            "opened": None
            if len(row) <= 7 or _is_blank(row[7])
            else row[7],
            "opened_at": None
            if len(row) <= 8 or _is_blank(row[8])
            else row[8],
        }
        try:
            ingredient = InventoryIngredient.model_validate(payload)
        except ValidationError as exc:
            raise InventoryInputError(
                f"Les données de la ligne {index} sont invalides."
            ) from exc

        normalized_name = " ".join(ingredient.name.casefold().split())
        if normalized_name in seen_names:
            raise InventoryInputError(
                f"L'ingrédient « {ingredient.name} » apparaît plusieurs fois."
            )
        seen_names.add(normalized_name)
        ingredient_data = ingredient.model_dump(mode="json")
        metadata = (manual_metadata or {}).get(ingredient.name, {})
        unit = metadata.get("unit")
        if isinstance(unit, str) and unit.strip():
            ingredient_data["unit"] = unit.strip()
        ingredients.append(ingredient_data)

    if not ingredients:
        raise InventoryInputError(
            "Ajoutez au moins un ingrédient avant de confirmer l'inventaire."
        )
    return ingredients


def save_confirmed_inventory(
    rows: list[list[Any]] | None,
    user_id: int,
    manual_metadata: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    ingredients = _parse_ingredient_rows(rows, manual_metadata)
    save_inventory(ingredients, user_id)
    return list_inventory(user_id)


def get_inventory(user_id: int) -> list[dict[str, Any]]:
    return list_inventory(user_id)
