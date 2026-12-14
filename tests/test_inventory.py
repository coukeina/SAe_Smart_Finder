import unittest
from typing import Any
from unittest.mock import MagicMock, patch

import psycopg

from smart_recipe_inventory_manager.auth import User
from smart_recipe_inventory_manager.service.inventory import (
    InventoryInputError,
    save_confirmed_inventory,
)
from smart_recipe_inventory_manager.storage.inventory_repository import (
    InventoryRepositoryError,
    list_inventory,
    save_inventory,
)
from smart_recipe_inventory_manager.ui_gradio import (
    build_demo,
    confirm_inventory,
)


class InventoryServiceTests(unittest.TestCase):
    def test_save_requires_at_least_one_valid_ingredient(self) -> None:
        for rows in (None, [], [["", "", ""]]):
            with self.subTest(rows=rows), self.assertRaises(InventoryInputError):
                save_confirmed_inventory(rows, 1)

    def test_save_validates_rows_before_persisting(self) -> None:
        inventory = [{"name": "Tomate", "quantity": 2.0, "needs_confirmation": False}]
        with (
            patch(
                "smart_recipe_inventory_manager.service.inventory.save_inventory"
            ) as save,
            patch(
                "smart_recipe_inventory_manager.service.inventory.list_inventory",
                return_value=inventory,
            ),
        ):
            result = save_confirmed_inventory([[" Tomate ", "2", "mûre"]], 1)

        self.assertEqual(result, inventory)
        save.assert_called_once_with(
            [
                {
                    "name": "Tomate",
                    "quantity": 2.0,
                    "maturity": "mûre",
                    "expiration_date": None,
                    "date_type": None,
                    "storage_location": None,
                    "opened": None,
                    "opened_at": None,
                }
            ],
            1,
        )

    def test_save_keeps_unit_for_manually_added_ingredient(self) -> None:
        with (
            patch(
                "smart_recipe_inventory_manager.service.inventory.save_inventory"
            ) as save,
            patch(
                "smart_recipe_inventory_manager.service.inventory.list_inventory",
                return_value=[],
            ),
        ):
            save_confirmed_inventory(
                [["Tomate", 2, None]],
                1,
                manual_metadata={
                    "Tomate": {
                        "source": "manuel",
                        "unit": "kg",
                    }
                },
            )

        save.assert_called_once_with(
            [
                {
                    "name": "Tomate",
                    "quantity": 2.0,
                    "maturity": None,
                    "expiration_date": None,
                    "date_type": None,
                    "storage_location": None,
                    "opened": None,
                    "opened_at": None,
                    "unit": "kg",
                }
            ],
            1,
        )

    def test_blank_dataframe_cells_are_saved_as_null(self) -> None:
        with (
            patch(
                "smart_recipe_inventory_manager.service.inventory.save_inventory"
            ) as save,
            patch(
                "smart_recipe_inventory_manager.service.inventory.list_inventory",
                return_value=[],
            ),
        ):
            save_confirmed_inventory([["Tomate", float("nan"), float("nan")]], 1)

        save.assert_called_once_with(
            [
                {
                    "name": "Tomate",
                    "quantity": None,
                    "maturity": None,
                    "expiration_date": None,
                    "date_type": None,
                    "storage_location": None,
                    "opened": None,
                    "opened_at": None,
                }
            ],
            1,
        )

    def test_save_rejects_negative_quantities_and_duplicate_names(self) -> None:
        with patch(
            "smart_recipe_inventory_manager.service.inventory.save_inventory"
        ) as save:
            for rows in (
                [["Tomate", "-1", ""]],
                [["Tomate", 1, ""], [" tomate ", 2, ""]],
            ):
                with self.subTest(rows=rows), self.assertRaises(InventoryInputError):
                    save_confirmed_inventory(rows, 1)

        save.assert_not_called()

    def test_save_accepts_valid_expiration_date(self) -> None:
        with (
            patch(
                "smart_recipe_inventory_manager.service.inventory.save_inventory"
            ) as save,
            patch(
                "smart_recipe_inventory_manager.service.inventory.list_inventory",
                return_value=[],
            ),
        ):
            save_confirmed_inventory([
                ["Lait", 1, None, True, "2026-12-20", "DLC",
                 "frigo", False, None]
            ], 1)

        ingredient = save.call_args.args[0][0]
        self.assertEqual(ingredient["expiration_date"], "2026-12-20")
        self.assertEqual(ingredient["date_type"], "DLC")

    def test_save_rejects_invalid_expiration_date(self) -> None:
        with (
            patch(
                "smart_recipe_inventory_manager.service.inventory.save_inventory"
            ) as save,
            self.assertRaises(InventoryInputError),
        ):
            save_confirmed_inventory([
                ["Lait", 1, None, True, "2026-02-30", "DLC",
                 "frigo", False, None]
            ], 1)

        save.assert_not_called()

class InventoryRepositoryTests(unittest.TestCase):
    def test_save_upserts_ingredients_and_inventory(self) -> None:
        connection = MagicMock()
        cursor = MagicMock()
        connection.__enter__.return_value = connection
        connection.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchone.side_effect = [(7,), (8,)]

        with patch(
            "smart_recipe_inventory_manager.storage.inventory_repository.get_connection",
            return_value=connection,
        ):
            count = save_inventory(
                [
                    {"name": "Tomate", "quantity": 2.0, "maturity": "mûre"},
                    {"name": "Oignon", "quantity": 1.0, "maturity": None},
                ],
                1,
            )

        self.assertEqual(count, 2)
        self.assertEqual(cursor.execute.call_count, 4)
        self.assertEqual(
            cursor.execute.call_args_list[0].args[1],
            ("Tomate", "tomate"),
        )
        self.assertEqual(
            cursor.execute.call_args_list[1].args[1],
            (7, 1, 2.0, None, "mûre", None, None, None, None, None, None),
        )

    def test_list_inventory_returns_records(self) -> None:
        expected: list[dict[str, Any]] = [
            {
                "name": "Tomate",
                "quantity": 2.0,
                "unit": None,
                "maturity": "mûre",
                "confidence": None,
                "needs_confirmation": False,
            }
        ]
        connection = MagicMock()
        cursor = MagicMock()
        connection.__enter__.return_value = connection
        connection.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchall.return_value = expected

        with patch(
            "smart_recipe_inventory_manager.storage.inventory_repository.get_connection",
            return_value=connection,
        ):
            result = list_inventory(1)

        self.assertEqual(result, expected)
        self.assertIn("ORDER BY i.normalized_name", cursor.execute.call_args.args[0])
        self.assertEqual(cursor.execute.call_args.args[1], (1,))

    def test_repository_errors_are_explicit(self) -> None:
        with (
            patch(
                "smart_recipe_inventory_manager.storage.inventory_repository.get_connection",
                side_effect=psycopg.OperationalError("database unavailable"),
            ),
            self.assertRaises(InventoryRepositoryError),
        ):
            save_inventory([{"name": "Tomate"}], 1)


class InventoryUiTests(unittest.TestCase):
    def test_confirm_inventory_returns_status_and_inventory_rows(self) -> None:
        inventory = [
            {
                "name": "Tomate",
                "quantity": 2.0,
                "unit": None,
                "maturity": "mûre",
                "confidence": None,
                "needs_confirmation": False,
            }
        ]
        with (
            patch(
                "smart_recipe_inventory_manager.ui_gradio.save_confirmed_inventory",
                return_value=inventory,
            ) as save,
            patch(
                "smart_recipe_inventory_manager.ui_gradio.get_user",
                return_value=User(7, "Ada", "Lovelace", "ada@example.com", "user"),
            ),
        ):
            request = MagicMock(username="7")
            rows, status = confirm_inventory([["Tomate", 2, "mûre"]], request)

        self.assertEqual(
            rows,
            [["Tomate", 2.0, None, "mûre", None, True,
              None, None, None, None, None]],
        )
        self.assertIn("1 ingrédient", status)
        save.assert_called_once_with(
            [["Tomate", 2, "mûre"]],
            7,
            manual_metadata={},
        )

    def test_confirm_inventory_passes_manual_unit_to_persistence(self) -> None:
        inventory = [
            {
                "name": "Tomate",
                "quantity": 2.0,
                "unit": "kg",
                "maturity": None,
                "confidence": None,
                "needs_confirmation": False,
            }
        ]
        manual_metadata = {
            "tomate": {
                "name": "Tomate",
                "source": "manuel",
                "unit": "kg",
            }
        }
        with (
            patch(
                "smart_recipe_inventory_manager.ui_gradio.save_confirmed_inventory",
                return_value=inventory,
            ) as save,
            patch(
                "smart_recipe_inventory_manager.ui_gradio.get_user",
                return_value=User(7, "Ada", "Lovelace", "ada@example.com", "user"),
            ),
        ):
            rows, status = confirm_inventory(
                [["Tomate", 2, None, True]],
                MagicMock(username="7"),
                manual_metadata,
            )

        save.assert_called_once_with(
            [["Tomate", 2, None, True]],
            7,
            manual_metadata={"Tomate": manual_metadata["tomate"]},
        )
        self.assertEqual(rows[0][2], "kg")
        self.assertIn("1 ingrédient", status)

    def test_demo_builds_with_editable_confirmation_table(self) -> None:
        demo = build_demo()

        self.assertIsNotNone(demo)
