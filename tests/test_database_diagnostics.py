import unittest
from unittest.mock import patch

import psycopg

from smart_recipe_inventory_manager.config import Settings
from smart_recipe_inventory_manager.storage.inventory_repository import (
    InventoryRepositoryError,
    save_inventory,
)
from smart_recipe_inventory_manager.storage.recipe_repository import (
    RecipeRepositoryError,
    list_recipes_for_embedding,
)


class DatabaseDiagnosticsTests(unittest.TestCase):
    def test_database_defaults_target_published_host_port(self):
        settings = Settings(_env_file=None)

        self.assertEqual(settings.db_host, "localhost")
        self.assertEqual(settings.db_port, 15432)

    def test_inventory_and_recipe_errors_log_connection_details(self):
        cases = (
            (
                "smart_recipe_inventory_manager.storage.inventory_repository.get_connection",
                save_inventory,
                ([{"name": "tomate"}], 1),
                InventoryRepositoryError,
                "Impossible d'enregistrer l'inventaire dans PostgreSQL.",
            ),
            (
                "smart_recipe_inventory_manager.storage.recipe_repository.get_connection",
                list_recipes_for_embedding,
                (),
                RecipeRepositoryError,
                "Impossible de charger les recettes pour leur indexation.",
            ),
        )

        for connection_path, operation, args, error_type, message in cases:
            with self.subTest(operation=operation.__name__):
                with (
                    patch(
                        connection_path,
                        side_effect=psycopg.OperationalError("connection refused"),
                    ),
                    self.assertLogs(
                        "smart_recipe_inventory_manager.storage.base",
                        level="ERROR",
                    ) as captured_logs,
                    self.assertRaisesRegex(error_type, message),
                ):
                    operation(*args)

                log_record = captured_logs.records[0]
                self.assertIn("host=", log_record.getMessage())
                self.assertIn("port=", log_record.getMessage())
                self.assertIn("connection refused", log_record.getMessage())
                self.assertIsNotNone(log_record.exc_info)
