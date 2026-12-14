import unittest
from unittest.mock import AsyncMock, patch

from smart_recipe_inventory_manager.ui_gradio import (
    _add_manual_ingredient,
    _clean_number,
    _format_metrics,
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

    def test_recipe_section_is_visible_in_build_demo(self):
        demo = build_demo()
        recipe_section = next(
            component
            for component in demo.config["components"]
            if component["type"] == "column"
            and component["props"].get("elem_id") == "recipes-section"
        )

        self.assertTrue(recipe_section["props"].get("visible", True))
        preferences_section = next(
            component
            for component in demo.config["components"]
            if component["type"] == "column"
            and component["props"].get("elem_id") == "preferences-section"
        )
        self.assertFalse(preferences_section["props"]["visible"])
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
            [["Tomate", 1, None, True]],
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
            [["café", None, None, True]],
            "cafe",
            None,
            None,
        )

        self.assertEqual(len(rows), 1)
        self.assertFalse(added)

    def test_add_manual_ingredient_rejects_plural_duplicate(self):
        rows, _, _, added = _add_manual_ingredient(
            [["Tomates", None, None, True]],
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

        self.assertEqual(rows, [["Épinard", 2, None, "Manuel", True]])
        self.assertEqual(
            metadata["epinard"],
            {"name": "Épinard", "source": "manuel", "unit": "kg"},
        )
        self.assertTrue(added)
