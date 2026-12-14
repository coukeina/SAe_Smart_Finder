import unittest
from unittest.mock import AsyncMock, patch

from smart_recipe_inventory_manager.ui_gradio import (
    _add_manual_ingredient,
    _clean_number,
    _format_metrics,
    _format_recipe,
    _recipe_match,
    build_demo,
    propose_recipes,
    show_ingredients,
)


class UiCallbacksExtendedTests(unittest.IsolatedAsyncioTestCase):
    def test_clean_number_edge_cases(self):
        self.assertIsNone(_clean_number(True))
        self.assertIsNone(_clean_number("123"))
        self.assertIsNone(_clean_number(float("nan")))
        self.assertEqual(_clean_number(42.5), 42.5)

    def test_format_metrics_with_missing_keys(self):
        metrics = {"vision_latency_ms": 150.0}
        formatted = _format_metrics(metrics)
        self.assertIn("Latence VLM", formatted)
        self.assertIn("non disponible", formatted)

    def test_recipe_match_percentage_uses_available_ingredients(self):
        percentage, matched, total = _recipe_match(
            {"ingredients": ["Tomates", "tomate", "épinard", "œuf"]},
            {"tomate", "epinards"},
        )

        self.assertEqual((percentage, matched, total), (67, 2, 3))

    def test_recipe_card_escapes_generated_content(self):
        card = _format_recipe(
            {
                "title": "<Soupe>",
                "ingredients": ["<tomate>"],
                "steps": ["Couper & cuire"],
            },
            {"tomate"},
        )

        self.assertIn("&lt;Soupe&gt;", card)
        self.assertIn("&lt;tomate&gt;", card)
        self.assertIn("Couper &amp; cuire", card)
        self.assertIn('aria-valuenow="100"', card)

    def test_demo_has_the_three_application_tabs(self):
        demo = build_demo()
        tab_labels = {
            component["props"].get("label")
            for component in demo.config["components"]
            if component["type"] == "tabitem"
        }

        self.assertEqual(tab_labels, {"Mon frigo", "Recettes", "Inventaire"})
        html_values = [
            component["props"]["value"]
            for component in demo.config["components"]
            if component["type"] == "html"
        ]
        self.assertTrue(any('class="sf-logo"' in value for value in html_values))
        self.assertTrue(any('action="/auth/logout"' in value for value in html_values))
        detailed_analysis = next(
            component
            for component in demo.config["components"]
            if component["type"] == "checkbox"
            and component["props"].get("label") == "Analyse détaillée"
        )
        self.assertTrue(detailed_analysis["props"]["value"])

    async def test_show_ingredients_no_image(self):
        rows, msg = await show_ingredients(None)
        self.assertEqual(rows, [])
        self.assertIn("Aucune image", msg)

    async def test_propose_recipes_no_ingredients(self):
        msg = await propose_recipes([], "vegan")
        self.assertIn("Affichez d'abord les ingrédients", msg)

    async def test_propose_recipes_passes_manual_ingredient_and_unit(self):
        recipes = {
            "recipes": [
                {
                    "title": "Tarte au café",
                    "ingredients": ["Café"],
                    "steps": ["Cuire."],
                    "cooking_time": "20 minutes",
                }
            ],
            "metrics": {},
        }
        with (
            patch(
                "smart_recipe_inventory_manager.ui_gradio.recipes_from_ingredients",
                new=AsyncMock(return_value=recipes),
            ) as generate,
            patch("smart_recipe_inventory_manager.ui_gradio.save_json"),
        ):
            await propose_recipes(
                [["Café", None, None, True]],
                None,
                manual_metadata={
                    "cafe": {
                        "name": "Café",
                        "source": "manuel",
                        "unit": "g",
                    }
                },
            )

        generate.assert_awaited_once_with(
            [
                {
                    "name": "Café",
                    "quantity": None,
                    "maturity": None,
                    "unit": "g",
                }
            ],
            preferences="",
        )


class ManualIngredientUiTests(unittest.TestCase):
    def test_add_manual_ingredient_rejects_empty_name(self):
        rows, metadata, message, added = _add_manual_ingredient([], "  ", None, None)

        self.assertEqual(rows, [])
        self.assertEqual(metadata, {})
        self.assertIn("Saisissez", message)
        self.assertFalse(added)

    def test_add_manual_ingredient_rejects_case_duplicate(self):
        rows, metadata, message, added = _add_manual_ingredient(
            [["Tomate", 1, None, "1 vue(s)"]],
            "TOMATE",
            None,
            None,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(metadata, {})
        self.assertIn("déjà", message)
        self.assertFalse(added)

    def test_add_manual_ingredient_rejects_accent_duplicate(self):
        rows, _, _, added = _add_manual_ingredient(
            [["café", None, None, "1 vue(s)"]],
            "cafe",
            None,
            None,
        )

        self.assertEqual(len(rows), 1)
        self.assertFalse(added)

    def test_add_manual_ingredient_rejects_plural_duplicate(self):
        rows, _, _, added = _add_manual_ingredient(
            [["Tomates", None, None, "1 vue(s)"]],
            "tomate",
            None,
            None,
        )

        self.assertEqual(len(rows), 1)
        self.assertFalse(added)

    def test_add_manual_ingredient_keeps_unit_and_source_metadata(self):
        rows, metadata, _, added = _add_manual_ingredient(
            [],
            "Épinard",
            2,
            "kg",
        )

        self.assertEqual(rows, [["Épinard", 2, None, "Manuel"]])
        self.assertEqual(
            metadata["epinard"],
            {"name": "Épinard", "source": "manuel", "unit": "kg"},
        )
        self.assertTrue(added)
