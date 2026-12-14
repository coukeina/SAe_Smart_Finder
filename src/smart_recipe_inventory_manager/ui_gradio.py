import asyncio
import json
import math
from collections.abc import Sequence
from datetime import UTC, datetime
from html import escape
from pathlib import Path

import gradio as gr

from .auth import AuthError, User, get_user
from .config import settings
from .ollama_client.base import (
    OllamaConnectionError,
    OllamaContextError,
    OllamaError,
    OllamaResponseError,
)
from .ollama_client.ollama_wrapper_iut import (
    OllamaConnectionError as WrapperConnectionError,
)
from .ollama_client.ollama_wrapper_iut import (
    OllamaResponseError as WrapperResponseError,
)
from .ollama_client.ollama_wrapper_iut import (
    OllamaWrapper,
)
from .service.core import (
    RecipeInputError,
    _is_detected_ingredient,
    _normalize_ingredient_name,
    analyze_photo,
    recipes_from_ingredients,
)
from .service.inventory import (
    InventoryInputError,
    get_inventory,
    save_confirmed_inventory,
)
from .service.photo_analysis import analyze_photos_detailed
from .storage.inventory_repository import InventoryRepositoryError
from .storage.recipe_repository import (
    RecipeRepositoryError,
    list_recipe_ingredient_names,
)


def save_json(name: str, payload: dict[str, object], stamp: str) -> Path:
    output_dir = Path(settings.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{name}_{stamp}.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _format_recipe(recipe: dict[str, object]) -> str:
    title = str(recipe.get("title") or "Recette proposée")
    recipe_text = f"## {title}\n"

    cooking_time = recipe.get("cooking_time")
    if cooking_time:
        recipe_text += f"\n**Temps de préparation :** {cooking_time}\n"

    ingredients = recipe.get("ingredients", [])
    if isinstance(ingredients, list) and ingredients:
        recipe_text += "\n### Ingrédients\n" + "\n".join(
            f"- {ingredient}" for ingredient in ingredients
        )

    steps = recipe.get("steps", [])
    if isinstance(steps, list) and steps:
        recipe_text += "\n\n### Préparation\n" + "\n".join(
            f"{index}. {step}" for index, step in enumerate(steps, start=1)
        )

    return recipe_text


def _format_metrics(
    metrics: dict[str, object],
    keys: Sequence[str] | None = None,
) -> str:
    labels = (
        ("vision_latency_ms", "Latence VLM"),
        ("generation_latency_ms", "Latence LLM"),
        ("generated_tokens", "Tokens générés"),
        ("tokens_per_second", "Débit de génération"),
        ("recipe_cosine_similarity", "Score cosine brut"),
    )
    lines = []
    for key, label in labels:
        if keys is not None and key not in keys:
            continue
        value = metrics.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if key == "recipe_cosine_similarity":
                formatted = repr(value)
            elif key == "generated_tokens":
                formatted = str(int(value))
            else:
                formatted = f"{value:.2f}"
            unit = (
                "" if key in {"generated_tokens", "recipe_cosine_similarity"} else " ms"
            )
            if key == "tokens_per_second":
                unit = " tokens/s"
            lines.append(f"- **{label} :** {formatted}{unit}")
        else:
            lines.append(f"- **{label} :** non disponible")
    return "\n".join(lines)


VISION_METRICS = ("vision_latency_ms",)
GENERATION_METRICS = (
    "generation_latency_ms",
    "generated_tokens",
    "tokens_per_second",
    "recipe_cosine_similarity",
)


def _error_message(error: Exception, context_hint: str, retry_hint: str) -> str:
    if isinstance(error, OllamaContextError):
        return context_hint
    if isinstance(error, OllamaConnectionError):
        return (
            "Le service Ollama est inaccessible. "
            "Vérifiez qu'il est démarré, puis réessayez."
        )
    if isinstance(error, OllamaResponseError):
        return f"Le modèle n'a pas renvoyé une réponse exploitable. {retry_hint}"
    if isinstance(error, (RecipeInputError, RecipeRepositoryError)):
        return str(error)
    return f"Une erreur Ollama est survenue : {error}"


def _clean_number(value: object) -> object:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return None if math.isnan(value) else value


def _rows_to_ingredients(rows: list[list[object]] | None) -> list[dict[str, object]]:
    ingredients = []
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or not row:
            continue
        name = row[0]
        if not isinstance(name, str) or not name.strip():
            continue
        maturity = row[2] if len(row) > 2 else None
        ingredients.append(
            {
                "name": name.strip(),
                "quantity": _clean_number(row[1]) if len(row) > 1 else None,
                "maturity": maturity
                if isinstance(maturity, str) and maturity.strip()
                else None,
            }
        )
    return ingredients


def _add_manual_ingredient(
    rows: list[list[object]] | None,
    name: str | None,
    quantity: object,
    unit: str | None,
    manual_metadata: dict[str, dict[str, object]] | None = None,
) -> tuple[list[list[object]], dict[str, dict[str, object]], str, bool]:
    updated_rows = [list(row) for row in rows or [] if isinstance(row, (list, tuple))]
    updated_metadata = {
        key: dict(value) for key, value in (manual_metadata or {}).items()
    }

    if not isinstance(name, str) or not name.strip():
        return (
            updated_rows,
            updated_metadata,
            "Saisissez ou choisissez un aliment.",
            False,
        )

    cleaned_name = name.strip()
    detected_names = {
        _normalize_ingredient_name(row[0])
        for row in updated_rows
        if row and isinstance(row[0], str) and row[0].strip()
    }
    if _is_detected_ingredient(cleaned_name, detected_names):
        return (
            updated_rows,
            updated_metadata,
            f"« {cleaned_name} » est déjà dans la liste.",
            False,
        )

    cleaned_quantity = _clean_number(quantity)
    if cleaned_quantity is not None and (
        not isinstance(cleaned_quantity, (int, float)) or cleaned_quantity < 0
    ):
        return (
            updated_rows,
            updated_metadata,
            "La quantité doit être positive ou nulle.",
            False,
        )
    cleaned_unit = unit.strip() if isinstance(unit, str) and unit.strip() else None

    updated_rows.append([cleaned_name, cleaned_quantity, None, "Manuel", True])
    updated_metadata[_normalize_ingredient_name(cleaned_name)] = {
        "name": cleaned_name,
        "source": "manuel",
        "unit": cleaned_unit,
    }
    return (
        updated_rows,
        updated_metadata,
        f"« {cleaned_name} » ajouté à la liste.",
        True,
    )


def _manual_metadata_for_rows(
    rows: list[list[object]] | None,
    manual_metadata: dict[str, dict[str, object]] | None,
) -> dict[str, dict[str, object]]:
    metadata_by_name = {}
    for ingredient in _rows_to_ingredients(rows):
        name = str(ingredient["name"])
        for normalized_name, metadata in (manual_metadata or {}).items():
            if _is_detected_ingredient(name, {normalized_name}):
                metadata_by_name[name] = metadata
                break
    return metadata_by_name


async def show_ingredients(
    image_path: str | None,
    photo_paths: str | list[str] | None = None,
) -> tuple[list[list[object]], str]:
    selected_paths: list[str] = []
    if image_path:
        selected_paths.append(image_path)

    if isinstance(photo_paths, list):
        selected_paths.extend(path for path in photo_paths if isinstance(path, str))
    elif isinstance(photo_paths, str):
        selected_paths.append(photo_paths)

    # Évite d'analyser deux fois la même photo si elle est aussi présente
    # dans les deux contrôles d'import.
    selected_paths = list(dict.fromkeys(selected_paths))
    if not selected_paths:
        return [], "Aucune image sélectionnée. Ajoutez une photo puis réessayez."

    ingredients: list[dict[str, object]] = []
    errors: list[str] = []
    vision_latency: list[float] = []

    for path in selected_paths:
        try:
            analysis = await analyze_photo(path)
        except OSError:
            errors.append("une photo n'a pas pu être lue")
            continue
        except (OllamaError, RecipeInputError) as error:
            errors.append(
                _error_message(
                    error,
                    context_hint=(
                        "Une photo contient trop d'informations pour être analysée. "
                        "Essayez une photo plus rapprochée."
                    ),
                    retry_hint="Réessayez avec une autre photo.",
                )
            )
            continue

        detected = analysis.get("ingredients", [])
        if isinstance(detected, list):
            ingredients.extend(item for item in detected if isinstance(item, dict))

        metrics = analysis.get("metrics")
        if isinstance(metrics, dict):
            latency = metrics.get("vision_latency_ms")
            if isinstance(latency, (int, float)) and not isinstance(latency, bool):
                vision_latency.append(float(latency))

    if not ingredients:
        if errors:
            return [], " ".join(dict.fromkeys(errors))
        return [], "Aucun ingrédient utilisable n'a été détecté dans les photos."

    # Fusionne les doublons provenant de plusieurs photos.
    merged: dict[str, dict[str, object]] = {}
    for item in ingredients:
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        key = name.strip().casefold()
        if key not in merged:
            merged[key] = dict(item)
            merged[key]["name"] = name.strip()
            continue

        quantity = item.get("quantity")
        existing_quantity = merged[key].get("quantity")
        if (
            isinstance(quantity, (int, float))
            and not isinstance(quantity, bool)
            and isinstance(existing_quantity, (int, float))
            and not isinstance(existing_quantity, bool)
        ):
            merged[key]["quantity"] = existing_quantity + quantity

    ingredients = list(merged.values())
    ingredient_rows = [
        [item.get("name"), item.get("quantity"), item.get("maturity")]
        for item in ingredients
    ]
    message = (
        f"{len(ingredient_rows)} ingrédient(s) détecté(s) par l'IA. "
        "Vous pouvez maintenant proposer des recettes."
    )
    if vision_latency:
        message += "\n\n" + _format_metrics(
            {"vision_latency_ms": sum(vision_latency) / len(vision_latency)},
            VISION_METRICS,
        )
    if errors:
        message += "\n\nCertaines photos n'ont pas pu être analysées."
    try:
        save_json(
            "ingredients",
            {"ingredients": ingredients},
            f"{datetime.now(tz=UTC):%Y%m%d_%H%M%S_%f}",
        )
    except OSError:
        message += "\n\nLe fichier JSON n'a pas pu être enregistré."
    return ingredient_rows, message


async def propose_recipes(
    ingredient_rows: list[list[object]] | None,
    user_preferences: str | None,
    servings: str | None = None,
    time_choice: str | None = None,
    manual_metadata: dict[str, dict[str, object]] | None = None,
) -> str:
    ingredients = _rows_to_ingredients(ingredient_rows)
    if not ingredients:
        return "Affichez d'abord les ingrédients de la photo pour obtenir des recettes."

    for ingredient in ingredients:
        metadata = _manual_metadata_for_rows(
            [[ingredient["name"]]],
            manual_metadata,
        ).get(str(ingredient["name"]))
        unit = metadata.get("unit") if metadata else None
        if isinstance(unit, str) and unit.strip():
            ingredient["unit"] = unit.strip()

    # Construire la chaîne de préférences complète
    pref_parts = []
    if servings and servings.strip():
        pref_parts.append(f"Pour {servings.strip()} personne(s).")
    if time_choice and time_choice.strip():
        pref_parts.append(f"Temps de préparation : {time_choice.strip()}.")
    if user_preferences and user_preferences.strip():
        pref_parts.append(user_preferences.strip())
    full_preferences = " ".join(pref_parts)

    try:
        result = await recipes_from_ingredients(
            ingredients,
            preferences=full_preferences,
        )
    except (OllamaError, RecipeInputError, RecipeRepositoryError) as error:
        return _error_message(
            error,
            context_hint=(
                "La liste d'ingrédients est trop longue pour être traitée. "
                "Retirez quelques ingrédients puis réessayez."
            ),
            retry_hint="Réessayez.",
        )

    recipes = result.get("recipes")
    if not isinstance(recipes, list) or not recipes:
        return "Les recettes générées ont un format invalide."

    message = "\n\n---\n\n".join(
        _format_recipe(recipe) for recipe in recipes if isinstance(recipe, dict)
    )
    metrics = result.get("metrics")
    if isinstance(metrics, dict):
        message += "\n\n### Métriques\n" + _format_metrics(metrics, GENERATION_METRICS)
    try:
        save_json(
            "recipes",
            {"recipes": recipes},
            f"{datetime.now(tz=UTC):%Y%m%d_%H%M%S_%f}",
        )
    except OSError:
        message += "\n\nLe fichier JSON n'a pas pu être enregistré."
    return message


def _inventory_rows(inventory: list[dict[str, object]]) -> list[list[object]]:
    return [
        [
            item.get("name"),
            item.get("quantity"),
            item.get("unit"),
            item.get("maturity"),
            item.get("confidence"),
            not item.get("needs_confirmation", True),
        ]
        for item in inventory
    ]


def confirm_inventory(
    ingredient_rows: list[list[object]] | None,
    request: gr.Request,
    manual_metadata: dict[str, dict[str, object]] | None = None,
) -> tuple[list[list[object]], str]:
    try:
        user = _authenticated_user(request)
        inventory = save_confirmed_inventory(
            ingredient_rows,
            user.id,
            manual_metadata=_manual_metadata_for_rows(
                ingredient_rows,
                manual_metadata,
            ),
        )
    except InventoryInputError as error:
        return [], str(error)
    except InventoryRepositoryError as error:
        return [], str(error)
    except AuthError as error:
        return [], str(error)

    rows = _inventory_rows(inventory)
    return rows, f"Inventaire confirmé : {len(rows)} ingrédient(s) enregistré(s)."


def _authenticated_user(request: gr.Request) -> User:
    user_id = request.username
    user = get_user(user_id) if user_id else None
    if user is None:
        raise InventoryInputError("Connectez-vous pour accéder à votre inventaire.")
    return user


def refresh_inventory(request: gr.Request) -> tuple[list[list[object]], str]:
    try:
        user = _authenticated_user(request)
        rows = _inventory_rows(get_inventory(user.id))
    except InventoryRepositoryError as error:
        return [], str(error)
    except (AuthError, InventoryInputError) as error:
        return [], str(error)
    return rows, f"{len(rows)} ingrédient(s) dans l'inventaire."


def session_user_label(request: gr.Request) -> str:
    try:
        user = _authenticated_user(request)
    except (AuthError, InventoryInputError) as error:
        return str(error)
    return f"Connecté en tant que **{escape(user.full_name)}**"


def load_manual_ingredient_suggestions() -> tuple[dict[str, object], str]:
    try:
        names = list_recipe_ingredient_names()
    except RecipeRepositoryError as error:
        return gr.update(choices=[]), str(error)
    return gr.update(choices=names), ""


CUSTOM_CSS = """
/* ==========================================
   SMARTFINDER — FOOD TECH UI
   ========================================== */

:root {
    --sf-bg: #070b12;
    --sf-surface: #0d131d;
    --sf-surface-2: #121a26;
    --sf-border: rgba(255,255,255,.09);
    --sf-text: #f5f7f2;
    --sf-muted: #8d96a5;
    --sf-lime: #b8ff3d;
    --sf-lime-soft: rgba(184,255,61,.12);
}


/* ---------- APP ---------- */

html,
body {
    margin: 0 !important;
    padding: 0 !important;
    min-height: 100% !important;
    background: #070b12 !important;
}

body {
    overflow-x: hidden !important;
}

.gradio-container {
    min-height: 100vh !important;

    background:
        radial-gradient(
            circle at 15% 5%,
            rgba(184,255,61,.07),
            transparent 28%
        ),
        radial-gradient(
            circle at 85% 30%,
            rgba(42,122,255,.06),
            transparent 28%
        ),
        #070b12 !important;
}

.gradio-container {
    max-width: none !important;
    width: 100% !important;
    margin: 0 !important;

    padding: 28px max(34px, calc((100vw - 1240px) / 2)) 80px !important;

    color: var(--sf-text) !important;
}


/* ---------- HEADER ---------- */

.sf-header {
    display: flex;
    align-items: center;
    justify-content: space-between;

    padding: 6px 0 28px;

    border-bottom: 1px solid var(--sf-border);
}

.sf-logo {
    color: white;

    font-size: 25px;
    font-weight: 900;

    letter-spacing: -1.4px;
}

.sf-logo span {
    color: var(--sf-lime);
    opacity: 1;
}

.sf-badge {
    padding: 8px 14px;

    border: 1px solid rgba(184,255,61,.25);
    border-radius: 100px;

    background: rgba(184,255,61,.05);

    color: #cfff7b;

    font-size: 11px;
    font-weight: 800;

    letter-spacing: 1px;
    text-transform: uppercase;
}

.sf-badge span {
    color: var(--sf-lime);
}


/* ---------- HERO ---------- */

.sf-hero {
    position: relative;

    padding: 85px 20px 58px;

    text-align: left;

    overflow: hidden;
}

.sf-hero::after {
    content: "✦";

    position: absolute;

    right: 7%;
    top: 38px;

    color: var(--sf-lime);

    font-size: 170px;
    line-height: 1;

    opacity: .09;

    transform: rotate(12deg);

    pointer-events: none;
}

.sf-eyebrow {
    color: var(--sf-lime) !important;

    margin-bottom: 18px;

    font-size: 11px !important;
    font-weight: 900 !important;

    letter-spacing: 2.5px !important;
    text-transform: uppercase;
}

.sf-hero h1 {
    max-width: 900px;

    margin: 0;

    color: #f7f8f4;

    font-size: clamp(50px, 7vw, 86px);
    line-height: .95;

    font-weight: 900;

    letter-spacing: -5px;
}

.sf-hero p {
    max-width: 600px;

    margin: 30px 0 0;

    color: var(--sf-muted);

    font-size: 18px;
    line-height: 1.65;
}


/* ---------- PROGRESS ---------- */

.sf-progress {
    display: flex;
    align-items: center;

    max-width: 700px;

    margin: 0 20px 70px;
}

.sf-step {
    display: flex;
    align-items: center;
    gap: 10px;

    color: #697384;

    font-size: 11px;
    font-weight: 900;

    letter-spacing: 1.2px;
    text-transform: uppercase;
}

.sf-step-number {
    display: flex;
    align-items: center;
    justify-content: center;

    width: 34px;
    height: 34px;

    border: 1px solid #293344;
    border-radius: 50%;

    font-size: 11px;
}

.sf-step.active {
    color: white;
}

.sf-step.active .sf-step-number {
    background: var(--sf-lime);

    border-color: var(--sf-lime);

    color: #071008;

    box-shadow:
        0 0 0 5px rgba(184,255,61,.08),
        0 0 30px rgba(184,255,61,.12);
}

.sf-step-line {
    flex: 1;

    height: 1px;

    margin: 0 18px;

    background: linear-gradient(
        90deg,
        #2c3746,
        #17202c
    );
}


/* ---------- SECTION TITLES ---------- */

.sf-section-title {
    margin: 0 10px 22px !important;
}

.sf-section-title h2 {
    margin: 5px 0 8px !important;

    color: #f7f8f4 !important;

    font-size: 31px !important;
    font-weight: 850 !important;

    letter-spacing: -1.3px !important;
}

.sf-section-title p {
    max-width: 680px;

    margin: 0 !important;

    color: var(--sf-muted) !important;

    font-size: 15px !important;
}

.sf-divider {
    margin-top: 90px !important;
    padding-top: 45px;

    border-top: 1px solid var(--sf-border);
}


/* ---------- CARDS ---------- */

.sf-card {
    position: relative;

    padding: 12px !important;

    border: 1px solid var(--sf-border) !important;
    border-radius: 30px !important;

    background:
        linear-gradient(
            145deg,
            rgba(255,255,255,.035),
            rgba(255,255,255,.012)
        ) !important;

    box-shadow:
        0 30px 80px rgba(0,0,0,.25) !important;

    overflow: hidden;
}

.sf-card::before {
    content: "";

    position: absolute;

    width: 220px;
    height: 220px;

    top: -120px;
    right: -100px;

    border-radius: 50%;

    background: var(--sf-lime);

    opacity: .035;

    filter: blur(20px);

    pointer-events: none;
}


/* ---------- IMAGE DROP ZONE ---------- */

.sf-image {
    min-height: 390px !important;

    border: 1px dashed rgba(184,255,61,.25) !important;
    border-radius: 23px !important;

    background:
        radial-gradient(
            circle at center,
            rgba(184,255,61,.055),
            transparent 50%
        ),
        #0a1019 !important;

    overflow: hidden !important;

    transition:
        border .25s ease,
        transform .25s ease,
        box-shadow .25s ease !important;
}

.sf-image:hover {
    border-color: rgba(184,255,61,.7) !important;

    transform: translateY(-2px);

    box-shadow:
        inset 0 0 40px rgba(184,255,61,.03),
        0 18px 45px rgba(0,0,0,.25);
}


/* ---------- BUTTONS ---------- */

.sf-primary-btn {
    min-height: 58px !important;

    border: 0 !important;
    border-radius: 17px !important;

    background:
        linear-gradient(
            110deg,
            #b8ff3d,
            #8bea32
        ) !important;

    color: #071008 !important;

    font-size: 14px !important;
    font-weight: 900 !important;

    letter-spacing: .2px;

    box-shadow:
        0 10px 30px rgba(184,255,61,.12) !important;

    transition:
        transform .2s ease,
        box-shadow .2s ease,
        filter .2s ease !important;
}

.sf-primary-btn:hover {
    transform: translateY(-3px) !important;

    filter: brightness(1.06);

    box-shadow:
        0 16px 45px rgba(184,255,61,.22) !important;
}

.sf-primary-btn:active {
    transform: scale(.985) !important;
}

.sf-secondary-btn {
    min-height: 52px !important;

    border: 1px solid var(--sf-border) !important;
    border-radius: 16px !important;

    background: #101824 !important;

    color: white !important;

    font-weight: 750 !important;

    transition: all .2s ease !important;
}

.sf-secondary-btn:hover {
    border-color: rgba(184,255,61,.35) !important;

    background: #151f2c !important;
}


/* ---------- TABLE ---------- */

.sf-table {
    border: 1px solid var(--sf-border) !important;
    border-radius: 20px !important;

    background: #0b111b !important;

    overflow: hidden !important;

    box-shadow: none !important;
}

.sf-table table {
    background: transparent !important;
}

.sf-table th {
    background: #101823 !important;

    color: #9ba6b6 !important;

    font-size: 11px !important;
    font-weight: 900 !important;

    letter-spacing: 1px !important;
    text-transform: uppercase !important;
}

.sf-table td {
    background: #0b111b !important;

    border-color: rgba(255,255,255,.055) !important;

    color: #f5f7f2 !important;
}


/* ---------- PREFERENCES ---------- */

.sf-preferences {
    border-radius: 18px !important;
}

.sf-preferences > div {
    border-color: var(--sf-border) !important;
}


/* ---------- RECIPE AREA ---------- */

.sf-recipes {
    position: relative;

    min-height: 220px;

    padding: 30px !important;

    border: 1px solid rgba(184,255,61,.13) !important;
    border-radius: 25px !important;

    background:
        radial-gradient(
            circle at 95% 0%,
            rgba(184,255,61,.08),
            transparent 30%
        ),
        #0c131d !important;

    box-shadow:
        0 30px 80px rgba(0,0,0,.2);
}

.sf-recipes h1,
.sf-recipes h2,
.sf-recipes h3 {
    color: #f7f8f4 !important;
}


/* ---------- STATUS ---------- */

.sf-status {
    margin: 15px 5px 0;

    color: #c5ceda;
}


/* ---------- INVENTORY ---------- */

.sf-inventory-card {
    padding: 26px !important;

    border: 1px solid var(--sf-border) !important;
    border-radius: 25px !important;

    background: #0b111a !important;
}


/* ---------- ANIMATION ---------- */

@keyframes sfReveal {
    from {
        opacity: 0;
        transform: translateY(18px);
    }

    to {
        opacity: 1;
        transform: translateY(0);
    }
}

.sf-card,
.sf-section-title,
.sf-recipes {
    animation: sfReveal .55s ease both;
}


/* ---------- FOOTER ---------- */

.sf-footer {
    margin-top: 70px;

    color: #525c69;

    text-align: center;

    font-size: 11px;

    letter-spacing: 1px;
    text-transform: uppercase;
}


/* ---------- MOBILE ---------- */

@media (max-width: 700px) {

    .gradio-container {
        padding: 18px 15px 55px !important;
    }

    .sf-header {
        padding-bottom: 18px;
    }

    .sf-badge {
        display: none;
    }

    .sf-hero {
        padding:
            55px 5px
            40px;
    }

    .sf-hero h1 {
        font-size: 48px;

        letter-spacing: -3px;
    }

    .sf-hero p {
        font-size: 16px;
    }

    .sf-hero::after {
        font-size: 100px;
    }

    .sf-progress {
        margin:
            0 5px
            45px;
    }

    .sf-step span:last-child {
        display: none;
    }

    .sf-step-line {
        margin: 0 9px;
    }

    .sf-section-title h2 {
        font-size: 26px !important;
    }

    .sf-divider {
        margin-top: 60px !important;
    }
    footer {
    display: none !important;
}
}
"""


def reveal_preferences():
    """Reveal recipe preferences after ingredient validation."""
    return gr.update(visible=True)


async def check_ollama_from_ui() -> str:
    def check() -> str:
        client = OllamaWrapper(
            base_url=settings.ollama_host,
            timeout_s=10.0,
        )
        version = client.get_version()
        models = client.list_models()
        names = ", ".join(model.name for model in models) or "aucun modèle"
        return f"Connexion OK — Ollama {version}\n\nModèles : {names}"

    try:
        return await asyncio.to_thread(check)
    except (WrapperConnectionError, WrapperResponseError) as error:
        return f"Échec du test Ollama : {error}"


def build_demo() -> gr.Blocks:
    """Build the SmartFinder user interface."""

    with gr.Blocks(
        title="SmartFinder",
        css=CUSTOM_CSS,
        theme=gr.themes.Base(
            primary_hue="lime",
            neutral_hue="slate",
            radius_size="lg",
            font=[
                gr.themes.GoogleFont("Inter"),
                "Arial",
                "sans-serif",
            ],
        ),
    ) as demo:
        # =========================
        # HEADER
        # =========================
        gr.HTML(
            """
            <div class="sf-header">
                <div class="sf-logo">
                    Smart<span>Finder</span>
                </div>

                <div class="sf-badge">
                    <span>●</span>
                    Smart food assistant
                </div>
            </div>
            """
        )
        with gr.Row():
            user_label = gr.Markdown("Chargement de la session…")
            gr.HTML(
                """
                <form action="/auth/logout" method="post">
                    <button class="sf-secondary-btn" type="submit">
                        Déconnexion
                    </button>
                </form>
                """
            )

        # =========================
        # HERO
        # =========================
        gr.HTML(
            """
            <section class="sf-hero">

                <div class="sf-eyebrow">
                    ✦ AI-POWERED FOOD ASSISTANT
                </div>

                <h1>
                    COOK WHAT<br>
                    YOU ALREADY HAVE.
                </h1>

                <p>
                    Ton frigo est probablement plus rempli que tu ne le penses.
                    Prends une photo. SmartFinder détecte tes aliments et
                    transforme ce que tu as déjà en idées de repas.
                </p>

            </section>
            """
        )

        # =========================
        # STEP 1 — PHOTO
        # =========================
        gr.HTML(
            """
            <div class="sf-section-title">
                <h2>01 — Montre-nous ce que tu as</h2>
                <p>
                    Une photo nette de ton frigo, placard
                    ou directement de tes aliments suffit.
                </p>
            </div>
            """
        )

        with gr.Group(elem_classes=["sf-card"]), gr.Row(equal_height=True):
            image_input = gr.Image(
                label="Photo de tes aliments",
                type="filepath",
                sources=["upload", "clipboard", "webcam"],
                height=330,
                elem_classes=["sf-image"],
            )

            photos_input = gr.File(
                label="Importer plusieurs photos",
                file_count="multiple",
                file_types=["image"],
                type="filepath",
            )

        with gr.Column():
            gr.Markdown(
                """
### Une bonne photo fait toute la différence

Pour obtenir une détection plus précise :

- garde les aliments **visibles**
- évite une photo trop sombre
- rapproche-toi si ton frigo est très rempli
- tu pourras **corriger les résultats** ensuite

L'IA ne doit utiliser que les aliments réellement détectés.
                    """
            )

            ingredients_button = gr.Button(
                "Analyser ma photo",
                variant="primary",
                elem_classes=["sf-primary-btn"],
            )
            detailed_analysis_input = gr.Checkbox(
                label="Analyse détaillée",
                value=True,
            )

        ingredients_status = gr.Markdown(elem_classes=["sf-status"])
        # =========================
        # STEP 2 — INGREDIENTS
        # =========================
        gr.HTML(
            """
    <div style="
        padding: 28px 26px;
        height: 100%;
        display: flex;
        flex-direction: column;
        justify-content: center;
    ">

        <div class="sf-eyebrow">
            BEFORE YOU SCAN
        </div>

        <h2 style="
            font-size: 28px;
            line-height: 1.1;
            letter-spacing: -1px;
            margin: 0 0 25px;
        ">
            Give the AI<br>
            something good to see.
        </h2>

        <div style="
            display:grid;
            gap:14px;
            color:#9aa4b3;
            font-size:14px;
        ">

            <div>
                <b style="color:#b8ff3d;">01</b>
                &nbsp; Garde les aliments visibles
            </div>

            <div>
                <b style="color:#b8ff3d;">02</b>
                &nbsp; Évite les photos trop sombres
            </div>

            <div>
                <b style="color:#b8ff3d;">03</b>
                &nbsp; Cadre au plus près des aliments
            </div>

            <div>
                <b style="color:#b8ff3d;">04</b>
                &nbsp; Vérifie la détection avant de cuisiner
            </div>

        </div>

        <div style="
            margin-top:28px;
            padding:14px 16px;
            border:1px solid rgba(184,255,61,.12);
            border-radius:14px;
            background:rgba(184,255,61,.04);
            color:#b6c0cd;
            font-size:12px;
            line-height:1.5;
        ">
            ✦ SmartFinder ne doit jamais inventer
            un aliment absent de la photo.
        </div>

    </div>
    """
        )

        resultats_photos = gr.State([])
        photo_affichee = gr.State(None)
        manual_metadata = gr.State({})

        photo_selectionnee = gr.Dropdown(
            label="Choisir une photo",
            choices=[],
        )

        ingredients_output = gr.Dataframe(
            headers=[
                "Aliment",
                "Quantité",
                "Maturité",
                "Vues photo/zone",
                "Sélectionné",
            ],
            datatype=["str", "number", "str", "str", "bool"],
            label="Ingrédients détectés",
            type="array",
            interactive=True,
            wrap=True,
            elem_classes=["sf-table"],
        )

        with gr.Row():
            manual_ingredient_input = gr.Dropdown(
                label="Aliment non détecté",
                choices=[],
                allow_custom_value=True,
                filterable=True,
            )
            manual_quantity_input = gr.Number(
                label="Quantité (optionnelle)",
                minimum=0,
            )
            manual_unit_input = gr.Textbox(
                label="Unité (optionnelle)",
                placeholder="g, ml, pièce...",
            )
            manual_add_button = gr.Button("Ajouter à ma liste")

        manual_status = gr.Markdown(elem_classes=["sf-status"])

        continue_button = gr.Button(
            "Tout est bon, continuer →",
            variant="primary",
            elem_classes=["sf-primary-btn"],
        )

        # =========================
        # PREFERENCES
        # Cachées au démarrage
        # =========================
        with gr.Column(
            visible=False, elem_id="preferences-section"
        ) as preferences_section:
            gr.HTML(
                """
                <div class="sf-divider sf-section-title">
                    <div class="sf-eyebrow">MAKE IT YOURS</div>
                    <h2>Comment veux-tu manger aujourd'hui ?</h2>
                    <p>
                        Donne-moi quelques préférences et je m'occupe du reste.
                    </p>
                </div>
                """
            )

            with gr.Row():
                servings_input = gr.Radio(
                    choices=["1", "2", "3", "4+"],
                    value="2",
                    label="👥 Pour combien de personnes ?",
                    elem_classes=["sf-preferences"],
                )

                time_input = gr.Radio(
                    choices=[
                        "⚡ Moins de 15 min",
                        "⏱️ Moins de 30 min",
                        "🍳 Peu importe",
                    ],
                    value="⏱️ Moins de 30 min",
                    label="Temps disponible",
                    elem_classes=["sf-preferences"],
                )

            preferences_input = gr.Textbox(
                label="Une envie particulière ?",
                placeholder="Healthy, végétarien, épicé, comfort food...",
                lines=2,
                elem_classes=["sf-preferences"],
            )

            recipes_button = gr.Button(
                "✦ Trouver mes recettes",
                variant="primary",
                elem_classes=["sf-primary-btn"],
            )

        # =========================
        # STEP 3 — RECIPES
        # =========================
        with gr.Column(elem_id="recipes-section"):
            gr.HTML(
                """
                <div class="sf-divider sf-section-title">
                    <div class="sf-eyebrow">SMART MATCHES</div>
                    <h2>03 — Voilà ce qu'on peut cuisiner ✦</h2>
                    <p>
                        Des recettes pensées à partir de ce que
                        tu as réellement chez toi.
                    </p>
                </div>
                """
            )

            recipe_output = gr.Markdown(
                """
### Tes recettes arrivent ici

Choisis tes préférences puis lance la génération.
                """,
                elem_classes=["sf-recipes"],
            )
            # =========================
        # INVENTORY
        # =========================
        gr.HTML(
            """
            <div class="sf-divider sf-section-title">
                <div class="sf-eyebrow">YOUR KITCHEN</div>
                <h2>Garde un œil sur ton stock.</h2>
                <p>
                    Ton inventaire reste disponible sans encombrer
                    ton parcours de génération de recettes.
                </p>
            </div>
            """
        )

        with gr.Accordion(
            " Ouvrir mon inventaire",
            open=False,
        ):
            gr.Markdown(
                """
Les ingrédients que tu confirmes sont sauvegardés ici.
Ajoute les aliments détectés quand tu souhaites les conserver.
                """
            )

            confirm_button = gr.Button(
                "＋ Ajouter les ingrédients détectés",
                elem_classes=["sf-secondary-btn"],
            )

            inventory_status = gr.Markdown()

            inventory_output = gr.Dataframe(
                headers=[
                    "Aliment",
                    "Quantité",
                    "Unité",
                    "Maturité",
                    "Confiance",
                    "Confirmé",
                ],
                label="Inventaire enregistré",
                type="array",
                interactive=False,
                wrap=True,
                elem_classes=["sf-table"],
            )

        gr.HTML(
            """
            <div class="sf-footer">
                SmartFinder · Cuisiner mieux · Gaspiller moins
            </div>
            """
        )

        async def analyser_photos(image_path, photo_paths, detailed_analysis=True):
            chemins = []

            if image_path:
                chemins.append(image_path)

            if isinstance(photo_paths, list):
                chemins.extend(photo_paths)
            elif isinstance(photo_paths, str):
                chemins.append(photo_paths)

            chemins = list(dict.fromkeys(chemins))

            if not chemins:
                return (
                    [],
                    "Ajoute au moins une photo.",
                    [],
                    gr.update(choices=[], value=None),
                    None,
                    {},
                )

            analysis = await analyze_photos_detailed(
                chemins,
                detailed=bool(detailed_analysis),
            )
            ingredients = analysis.ingredients
            if not ingredients:
                message = "Aucun ingrédient utilisable n'a été détecté dans les photos."
                if analysis.failures:
                    message += "\n\n⚠️ " + "\n\n".join(analysis.failures)
                return (
                    [],
                    message,
                    [],
                    gr.update(choices=[], value=None),
                    None,
                    {},
                )

            ingredient_rows = [
                [
                    item["name"],
                    item.get("quantity"),
                    item.get("maturity"),
                    f"{item['view_count']} vue(s)",
                    True,
                ]
                for item in ingredients
            ]
            photo_label = f"Toutes les photos ({len(chemins)})"
            resultats = [
                {
                    "photo": photo_label,
                    "lignes": ingredient_rows,
                    "manual_metadata": {},
                }
            ]
            message = (
                f"{len(ingredient_rows)} ingrédient(s) détecté(s) sur "
                f"{analysis.successful_views}/{analysis.total_views} vue(s)."
            )
            if analysis.average_latency_ms is not None:
                message += "\n\n" + _format_metrics(
                    {"vision_latency_ms": analysis.average_latency_ms},
                    VISION_METRICS,
                )
            if analysis.failures:
                message += "\n\n⚠️ Certaines analyses ont échoué :\n\n"
                message += "\n\n".join(analysis.failures)

            try:
                save_json(
                    "ingredients",
                    {"ingredients": ingredients},
                    f"{datetime.now(tz=UTC):%Y%m%d_%H%M%S_%f}",
                )
            except OSError:
                message += "\n\nLe fichier JSON n'a pas pu être enregistré."

            return (
                ingredient_rows,
                message,
                resultats,
                gr.update(choices=[photo_label], value=photo_label),
                photo_label,
                {},
            )

        def changer_photo(
            nouvelle_photo,
            ancienne_photo,
            lignes,
            resultats,
            current_manual_metadata,
        ):
            # Sauvegarde les corrections de la photo affichée.
            for resultat in resultats or []:
                if resultat["photo"] == ancienne_photo:
                    resultat["lignes"] = lignes
                    resultat["manual_metadata"] = current_manual_metadata
                    break

            # Charge le tableau de la photo choisie.
            for resultat in resultats or []:
                if resultat["photo"] == nouvelle_photo:
                    return (
                        resultat["lignes"],
                        resultats,
                        nouvelle_photo,
                        resultat.get("manual_metadata", {}),
                    )

            return [], resultats, None, {}

        def ajouter_aliment_manuel(
            ingredient_rows,
            name,
            quantity,
            unit,
            current_manual_metadata,
            current_photo,
            resultats,
        ):
            updated_rows, updated_metadata, message, added = _add_manual_ingredient(
                ingredient_rows,
                name,
                quantity,
                unit,
                current_manual_metadata,
            )
            if added:
                for resultat in resultats or []:
                    if resultat["photo"] == current_photo:
                        resultat["lignes"] = updated_rows
                        resultat["manual_metadata"] = updated_metadata
                        break
            return (
                updated_rows,
                message,
                None if added else name,
                None if added else quantity,
                "" if added else unit,
                updated_metadata,
                resultats,
            )

        # =========================
        # EVENTS
        # =========================

        ingredients_button.click(
            fn=analyser_photos,
            inputs=[image_input, photos_input, detailed_analysis_input],
            outputs=[
                ingredients_output,
                ingredients_status,
                resultats_photos,
                photo_selectionnee,
                photo_affichee,
                manual_metadata,
            ],
        )

        photo_selectionnee.input(
            fn=changer_photo,
            inputs=[
                photo_selectionnee,
                photo_affichee,
                ingredients_output,
                resultats_photos,
                manual_metadata,
            ],
            outputs=[
                ingredients_output,
                resultats_photos,
                photo_affichee,
                manual_metadata,
            ],
        )

        manual_add_button.click(
            fn=ajouter_aliment_manuel,
            inputs=[
                ingredients_output,
                manual_ingredient_input,
                manual_quantity_input,
                manual_unit_input,
                manual_metadata,
                photo_affichee,
                resultats_photos,
            ],
            outputs=[
                ingredients_output,
                manual_status,
                manual_ingredient_input,
                manual_quantity_input,
                manual_unit_input,
                manual_metadata,
                resultats_photos,
            ],
        )

        continue_button.click(
            fn=reveal_preferences,
            outputs=[preferences_section],
        )

        # Pour l'instant on conserve exactement le callback backend
        # existant. Les contrôles portions/temps seront connectés
        # à l'étape suivante.
        recipes_button.click(
            fn=propose_recipes,
            inputs=[
                ingredients_output,
                preferences_input,
                servings_input,
                time_input,
                manual_metadata,
            ],
            outputs=[recipe_output],
        )

        confirm_button.click(
            fn=confirm_inventory,
            inputs=[ingredients_output, manual_metadata],
            outputs=[
                inventory_output,
                inventory_status,
            ],
        )

        demo.load(
            fn=load_manual_ingredient_suggestions,
            outputs=[manual_ingredient_input, manual_status],
        )

        demo.load(
            fn=refresh_inventory,
            outputs=[
                inventory_output,
                inventory_status,
            ],
        )
        demo.load(
            fn=session_user_label,
            outputs=[user_label],
        )

    return demo


if __name__ == "__main__":
    raise SystemExit(
        "Lancez SmartFinder via `python -m smart_recipe_inventory_manager.web_app`."
    )
