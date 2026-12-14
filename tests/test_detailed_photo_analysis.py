import asyncio
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from smart_recipe_inventory_manager.ollama_client.base import OllamaResponseError
from smart_recipe_inventory_manager.service.photo_analysis import (
    _create_zone_views,
    analyze_photos_detailed,
    merge_ingredient_observations,
)


class FakeVLM:
    def __init__(self, names_by_view=None, failing_view=None, delay=0):
        self.names_by_view = names_by_view or {}
        self.failing_view = failing_view
        self.delay = delay
        self.active_calls = 0
        self.max_active_calls = 0
        self.calls = []

    async def detect_ingredients(self, image_path, prompt, schema=None):
        self.calls.append(image_path)
        self.active_calls += 1
        self.max_active_calls = max(self.max_active_calls, self.active_calls)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.failing_view and self.failing_view in image_path:
                raise OllamaResponseError("simulated VLM failure")
            names = self.names_by_view.get(Path(image_path).name, [])
            return {
                "ingredients": [
                    {"name": name, "quantity": quantity, "maturity": None}
                    for name, quantity in names
                ]
            }
        finally:
            self.active_calls -= 1


def make_photo(path: Path, size=(100, 100)):
    Image.new("RGB", size, color="white").save(path, format="JPEG")


class DetailedPhotoAnalysisTests(unittest.IsolatedAsyncioTestCase):
    def test_merge_normalizes_accents_case_and_plurals_and_keeps_max_quantity(self):
        merged = merge_ingredient_observations(
            [
                ("photo 1, entire", [{"name": "Tomates", "quantity": 2}]),
                ("photo 1, zone", [{"name": "tomate", "quantity": 5}]),
                ("photo 2, entire", [{"name": "TOMATE", "quantity": 3}]),
                ("photo 2, zone", [{"name": "Épinards", "quantity": 1}]),
                ("photo 3, zone", [{"name": "epinard", "quantity": 4}]),
            ]
        )

        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["name"], "Tomates")
        self.assertEqual(merged[0]["quantity"], 5)
        self.assertEqual(merged[0]["view_count"], 3)
        self.assertEqual(merged[1]["view_count"], 2)
        self.assertEqual(merged[1]["quantity"], 4)

    async def test_detailed_analysis_creates_four_overlapping_zones(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            photo = Path(temporary_directory) / "fridge.jpg"
            make_photo(photo)
            original_bytes = photo.read_bytes()
            zone_views = _create_zone_views(str(photo), 1, temporary_directory)
            dimensions = []
            for view in zone_views:
                with Image.open(view.image_path) as zone_image:
                    dimensions.append(zone_image.size)
            self.assertEqual(photo.read_bytes(), original_bytes)

        self.assertEqual(len(zone_views), 4)
        self.assertEqual(dimensions, [(58, 58)] * 4)

    async def test_partial_zone_failure_keeps_successful_detections(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            photo = Path(temporary_directory) / "fridge.jpg"
            make_photo(photo)
            vlm = FakeVLM(
                names_by_view={"photo-1-zone-2.png": [("Tomates", 2)]},
                failing_view="zone-1.png",
            )

            result = await analyze_photos_detailed([str(photo)], vlm=vlm)

        self.assertEqual(len(result.ingredients), 1)
        self.assertEqual(result.ingredients[0]["name"], "Tomates")
        self.assertTrue(
            any("zone haut gauche" in failure for failure in result.failures)
        )

    async def test_analysis_limits_concurrency_to_three_calls(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            photos = [
                Path(temporary_directory) / "fridge-1.jpg",
                Path(temporary_directory) / "fridge-2.jpg",
            ]
            for photo in photos:
                make_photo(photo)
            vlm = FakeVLM(delay=0.01)

            result = await analyze_photos_detailed(
                [str(photo) for photo in photos], vlm=vlm
            )

        self.assertEqual(result.total_views, 10)
        self.assertEqual(len(vlm.calls), 10)
        self.assertEqual(vlm.max_active_calls, 3)

    async def test_non_detailed_analysis_uses_only_the_original_photo(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            photo = Path(temporary_directory) / "fridge.jpg"
            make_photo(photo)
            vlm = FakeVLM()

            result = await analyze_photos_detailed(
                [str(photo)],
                detailed=False,
                vlm=vlm,
            )

        self.assertEqual(len(vlm.calls), 1)
        self.assertEqual(result.total_views, 1)
