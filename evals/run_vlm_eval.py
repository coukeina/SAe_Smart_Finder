import asyncio
import json
import unicodedata
from pathlib import Path
from typing import Any

from smart_recipe_inventory_manager.service.core import analyze_photo

EVALS_DIR = Path(__file__).resolve().parent
DATASET_PATH = EVALS_DIR / "dataset.json"
IMAGES_DIR = EVALS_DIR / "images"
REPORT_PATH = EVALS_DIR / "report.md"


def _normalize_name(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name.casefold().strip())
    return "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )


def calculate_metrics(
    expected: list[str], detected: list[str]
) -> dict[str, int | float]:
    expected_names = {_normalize_name(name) for name in expected}
    detected_names = {_normalize_name(name) for name in detected}
    true_positives = len(expected_names & detected_names)
    invented = len(detected_names - expected_names)
    missed = len(expected_names - detected_names)

    return {
        "precision": (true_positives / len(detected_names) if detected_names else 0.0),
        "recall": true_positives / len(expected_names) if expected_names else 0.0,
        "invented": invented,
        "true_positives": true_positives,
        "missed": missed,
    }


async def evaluate_image(
    image_path: Path,
    expected: list[str],
    vlm: Any = None,
) -> dict[str, Any]:
    analysis = await analyze_photo(str(image_path), vlm=vlm)
    detected = [item["name"] for item in analysis["ingredients"]]
    metrics = calculate_metrics(expected, detected)
    return {
        "image": image_path.name,
        "expected": expected,
        "detected": detected,
        **metrics,
    }


async def evaluate_dataset(
    dataset_path: Path = DATASET_PATH,
    images_dir: Path = IMAGES_DIR,
    vlm: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, int | float]]:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    if not isinstance(dataset, list):
        raise TypeError("Le jeu d'évaluation doit être une liste d'entrées.")

    results = []
    for index, entry in enumerate(dataset):
        if not isinstance(entry, dict):
            raise TypeError(f"L'entrée {index + 1} doit être un objet JSON.")
        image = entry.get("image")
        expected = entry.get("ingredients_attendus")
        if (
            not isinstance(image, str)
            or not image
            or Path(image).name != image
            or not isinstance(expected, list)
            or not all(isinstance(name, str) and name.strip() for name in expected)
        ):
            raise ValueError(f"L'entrée {index + 1} ne respecte pas le format attendu.")

        image_path = images_dir / image
        if not image_path.is_file():
            raise FileNotFoundError(f"Image d'évaluation introuvable : {image_path}")
        results.append(await evaluate_image(image_path, expected, vlm=vlm))

    true_positives = sum(result["true_positives"] for result in results)
    invented = sum(result["invented"] for result in results)
    missed = sum(result["missed"] for result in results)
    summary = {
        "precision": (
            true_positives / (true_positives + invented)
            if true_positives + invented
            else 0.0
        ),
        "recall": (
            true_positives / (true_positives + missed)
            if true_positives + missed
            else 0.0
        ),
        "invented": invented,
    }
    return results, summary


def render_report(
    results: list[dict[str, Any]],
    summary: dict[str, int | float],
) -> str:
    lines = [
        "# Évaluation de la détection VLM",
        "",
        "| Image | Précision | Rappel | Ingrédients inventés |",
        "|---|---:|---:|---:|",
    ]
    for result in results:
        lines.append(
            f"| {result['image']} | {result['precision']:.1%} "
            f"| {result['recall']:.1%} | {result['invented']} |"
        )
    lines.extend(
        [
            "",
            "## Résultat global",
            "",
            f"- Précision : {summary['precision']:.1%}",
            f"- Rappel : {summary['recall']:.1%}",
            f"- Ingrédients inventés : {summary['invented']}",
            "",
        ]
    )
    return "\n".join(lines)


async def run_evaluation() -> None:
    results, summary = await evaluate_dataset()
    REPORT_PATH.write_text(render_report(results, summary), encoding="utf-8")
    print(f"Rapport écrit dans {REPORT_PATH}")


def main() -> None:
    asyncio.run(run_evaluation())


if __name__ == "__main__":
    main()
