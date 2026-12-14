import asyncio
import math
import tempfile
import time
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps
from fastapi import logger

from ..ollama_client.base import OllamaError
from ..ollama_client.vlm import OllamaVLM
from .core import (
    _is_detected_ingredient,
    _normalize_ingredient_name,
    detect_ingredients,
)

logger = logging.getLogger(__name__)

MAX_CONCURRENT_VLM_CALLS = 3


@dataclass(frozen=True)
class DetectionView:
    label: str
    image_path: str


@dataclass(frozen=True)
class PhotoAnalysisResult:
    ingredients: list[dict[str, Any]]
    failures: tuple[str, ...]
    successful_views: int
    total_views: int
    average_latency_ms: float | None


def _zone_boxes(width: int, height: int) -> tuple[tuple[int, int, int, int], ...]:
    left_end = max(1, min(width, math.ceil(width * 0.575)))
    right_start = max(0, min(width - 1, math.floor(width * 0.425)))
    top_end = max(1, min(height, math.ceil(height * 0.575)))
    bottom_start = max(0, min(height - 1, math.floor(height * 0.425)))
    return (
        (0, 0, left_end, top_end),
        (right_start, 0, width, top_end),
        (0, bottom_start, left_end, height),
        (right_start, bottom_start, width, height),
    )


def _create_zone_views(
    image_path: str,
    photo_number: int,
    temporary_directory: str,
) -> list[DetectionView]:
    zones = ("haut gauche", "haut droit", "bas gauche", "bas droit")
    views = []
    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source)
        width, height = image.size
        for zone_number, (box, zone_name) in enumerate(
            zip(_zone_boxes(width, height), zones, strict=True),
            start=1,
        ):
            crop_path = (
                Path(temporary_directory)
                / f"photo-{photo_number}-zone-{zone_number}.png"
            )
            image.crop(box).save(crop_path, format="PNG")
            views.append(
                DetectionView(
                    label=f"Photo {photo_number}, zone {zone_name}",
                    image_path=str(crop_path),
                )
            )
    return views


def _same_ingredient(left: str, right: str) -> bool:
    left_key = _normalize_ingredient_name(left)
    right_key = _normalize_ingredient_name(right)
    return _is_detected_ingredient(left, {right_key}) or _is_detected_ingredient(
        right, {left_key}
    )


def merge_ingredient_observations(
    observations: Sequence[tuple[str, Sequence[Mapping[str, Any]]]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    sources_by_ingredient: list[set[str]] = []

    for source, items in observations:
        for item in items:
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            clean_name = name.strip()
            index = next(
                (
                    candidate_index
                    for candidate_index, existing in enumerate(merged)
                    if _same_ingredient(clean_name, str(existing["name"]))
                ),
                None,
            )
            if index is None:
                merged.append(
                    {
                        "name": clean_name,
                        "quantity": None,
                        "maturity": None,
                    }
                )
                sources_by_ingredient.append(set())
                index = len(merged) - 1

            existing = merged[index]
            sources_by_ingredient[index].add(source)
            quantity = item.get("quantity")
            if (
                isinstance(quantity, (int, float))
                and not isinstance(quantity, bool)
                and math.isfinite(quantity)
            ):
                current_quantity = existing["quantity"]
                if current_quantity is None or quantity > current_quantity:
                    existing["quantity"] = quantity

            maturity = item.get("maturity")
            if (
                existing["maturity"] is None
                and isinstance(maturity, str)
                and maturity.strip()
            ):
                existing["maturity"] = maturity.strip()

    for ingredient, sources in zip(merged, sources_by_ingredient, strict=True):
        ingredient["view_count"] = len(sources)
    return merged


async def analyze_photos_detailed(
    image_paths: Sequence[str],
    detailed: bool = True,
    vlm: OllamaVLM | None = None,
) -> PhotoAnalysisResult:
    selected_paths = list(dict.fromkeys(path for path in image_paths if path))
    if not selected_paths:
        return PhotoAnalysisResult([], (), 0, 0, None)

    views: list[DetectionView] = []
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="smartfinder-photo-zones-") as temp_dir:
        for photo_number, image_path in enumerate(selected_paths, start=1):
            views.append(
                DetectionView(f"Photo {photo_number}, image entière", image_path)
            )
            if detailed:
                try:
                    views.extend(_create_zone_views(image_path, photo_number, temp_dir))
                except OSError:
                    failures.append(
                        f"Les zones de la photo {photo_number} n'ont pas pu être préparées."
                    )

        adapter = vlm if vlm is not None else OllamaVLM()
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_VLM_CALLS)

        async def analyze_view(
            view: DetectionView,
        ) -> tuple[DetectionView, list[dict[str, Any]], float, str | None]:
            async with semaphore:
                started_at = time.perf_counter()
                try:
                    detection = await detect_ingredients(view.image_path, vlm=adapter)
                except (OSError, OllamaError):
                    logger.exception("Échec de l'analyse de %s", view.label)
                    return (
                        view,
                        [],
                        (time.perf_counter() - started_at) * 1000,
                        f"L'analyse de {view.label} a échoué.",
                    )
                return (
                    view,
                    detection["ingredients"],
                    (time.perf_counter() - started_at) * 1000,
                    None,
                )

        results = await asyncio.gather(*(analyze_view(view) for view in views))

    observations = []
    latencies = []
    for view, ingredients, latency, failure in results:
        if failure is not None:
            failures.append(failure)
            continue
        observations.append((view.label, ingredients))
        latencies.append(latency)

    return PhotoAnalysisResult(
        ingredients=merge_ingredient_observations(observations),
        failures=tuple(failures),
        successful_views=len(observations),
        total_views=len(views),
        average_latency_ms=sum(latencies) / len(latencies) if latencies else None,
    )
