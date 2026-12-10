import json
import tempfile
import unittest
from pathlib import Path

from evals.run_vlm_eval import (
    calculate_metrics,
    evaluate_dataset,
    render_report,
)
from smart_recipe_inventory_manager.ollama_client.vlm import OllamaVLM


class FakeVLM(OllamaVLM):
    def __init__(self, names: list[str]) -> None:
        self.names = names

    async def detect_ingredients(
        self,
        image_path: str,
        prompt: str,
        schema: dict | None = None,
    ) -> dict:
        return {
            "ingredients": [
                {"name": name, "quantity": None, "maturity": None}
                for name in self.names
            ]
        }


class VlmEvaluationTests(unittest.IsolatedAsyncioTestCase):
    def test_calculate_metrics_ignores_case_and_accents(self):
        metrics = calculate_metrics(
            ["Tomates", "épinards"],
            ["tomates", "EPINARDS", "fromage"],
        )

        self.assertEqual(metrics["precision"], 2 / 3)
        self.assertEqual(metrics["recall"], 1.0)
        self.assertEqual(metrics["invented"], 1)

    async def test_evaluate_dataset_with_fake_vlm_and_report(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            images_dir = root / "images"
            images_dir.mkdir()
            image_path = images_dir / "photo.jpg"
            image_path.write_bytes(b"fake image")
            dataset_path = root / "dataset.json"
            dataset_path.write_text(
                json.dumps(
                    [
                        {
                            "image": "photo.jpg",
                            "ingredients_attendus": ["tomates", "poivron"],
                        }
                    ]
                ),
                encoding="utf-8",
            )

            results, summary = await evaluate_dataset(
                dataset_path,
                images_dir,
                vlm=FakeVLM(["tomates", "fromage"]),
            )
            report = render_report(results, summary)

        self.assertEqual(results[0]["invented"], 1)
        self.assertEqual(summary["precision"], 0.5)
        self.assertEqual(summary["recall"], 0.5)
        self.assertIn("photo.jpg", report)
        self.assertIn("Ingrédients inventés : 1", report)
