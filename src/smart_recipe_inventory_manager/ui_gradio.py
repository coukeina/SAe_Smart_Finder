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


def _recipe_match(
    recipe: dict[str, object],
    available_names: set[str],
) -> tuple[int, int, int]:
    raw_ingredients = recipe.get("ingredients")
    if not isinstance(raw_ingredients, list):
        return 0, 0, 0

    ingredients = []
    for ingredient in raw_ingredients:
        if isinstance(ingredient, str) and ingredient.strip():
            clean_name = ingredient.strip()
            normalized = _normalize_ingredient_name(clean_name)
            if not any(
                _is_detected_ingredient(clean_name, {_normalize_ingredient_name(item)})
                or _is_detected_ingredient(item, {normalized})
                for item in ingredients
            ):
                ingredients.append(clean_name)

    total = len(ingredients)
    matched = sum(
        _is_detected_ingredient(name, available_names) for name in ingredients
    )
    percentage = round(100 * matched / total) if total else 0
    return percentage, matched, total


def _format_recipe(
    recipe: dict[str, object],
    available_names: set[str],
) -> str:
    title = escape(str(recipe.get("title") or "Recette proposée"))
    cooking_time = recipe.get("cooking_time")
    ingredients = recipe.get("ingredients")
    ingredients = ingredients if isinstance(ingredients, list) else []
    steps = recipe.get("steps")
    steps = steps if isinstance(steps, list) else []
    percentage, matched, total = _recipe_match(recipe, available_names)

    cooking_time_html = (
        f'<p class="sf-recipe-time">{escape(str(cooking_time))}</p>'
        if cooking_time
        else ""
    )
    ingredients_html = "".join(
        f"<li>{escape(str(ingredient))}</li>"
        for ingredient in ingredients
        if isinstance(ingredient, str)
    )
    steps_html = "".join(
        f"<li>{escape(str(step))}</li>" for step in steps if isinstance(step, str)
    )

    return f"""
        <article class="sf-recipe-card">
            <div class="sf-recipe-heading">
                <h3>{title}</h3>
                {cooking_time_html}
            </div>
            <div class="sf-match">
                <div class="sf-match-label">
                    <span>Correspondance avec ton frigo</span>
                    <strong>{percentage} %</strong>
                </div>
                <div class="sf-match-track" role="progressbar"
                     aria-valuemin="0" aria-valuemax="100"
                     aria-valuenow="{percentage}">
                    <span style="width: {percentage}%"></span>
                </div>
                <p>{matched} ingrédient(s) possédé(s) sur {total}</p>
            </div>
            <div class="sf-recipe-details">
                <section>
                    <h4>Ingrédients</h4>
                    <ul>{ingredients_html}</ul>
                </section>
                <section>
                    <h4>Préparation</h4>
                    <ol>{steps_html}</ol>
                </section>
            </div>
        </article>
    """


def _format_recipe_metrics(metrics: dict[str, object]) -> str:
    lines = _format_metrics(metrics, GENERATION_METRICS).splitlines()
    rows = []
    for line in lines:
        label, separator, value = line.removeprefix("- **").partition(" :** ")
        if separator:
            rows.append(
                f"<div><span>{escape(label)}</span><strong>{escape(value)}</strong></div>"
            )
    if not rows:
        return ""
    return (
        '<section class="sf-recipe-metrics"><h3>Métriques</h3>'
        + "".join(rows)
        + "</section>"
    )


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

    updated_rows.append([cleaned_name, cleaned_quantity, None, "Manuel"])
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

    available_names = {
        _normalize_ingredient_name(str(ingredient["name"]))
        for ingredient in ingredients
    }
    recipe_cards = [
        _format_recipe(recipe, available_names)
        for recipe in recipes
        if isinstance(recipe, dict)
    ]
    if not recipe_cards:
        return "Les recettes générées ont un format invalide."
    message = '<div class="sf-recipe-list">' + "".join(recipe_cards) + "</div>"
    metrics = result.get("metrics")
    if isinstance(metrics, dict):
        message += _format_recipe_metrics(metrics)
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
/* Structure Gradio. Couleurs et typographie dans sauge/interface.css. */
html, body { margin: 0 !important; padding: 0 !important; }
.gradio-container { max-width: none !important; width: 100% !important; margin: 0 !important; }
.sf-app-header { align-items: center; }
.sf-logo { display: flex; align-items: center; }
.sf-logo svg { width: 30px; height: 30px; color: var(--sf-lime); }
.sf-user-label { margin-left: auto; text-align: right; }
.sf-logout-form button { padding: 10px 16px; border-radius: 30px; cursor: pointer; }
.sf-hero { text-align: left; overflow: hidden; }
.sf-hero::after { position: absolute; pointer-events: none; }
.sf-eyebrow { font-size: 11px !important; font-weight: 900; letter-spacing: 2.5px; text-transform: uppercase; }
.sf-section-title h2 { margin: 5px 0 8px !important; }
.sf-section-title p { max-width: 680px; margin: 0 !important; font-size: 15px !important; }
.sf-divider { margin-top: 90px !important; padding-top: 45px; border-top: 1px solid var(--sf-border); }
.sf-image { min-height: 390px !important; overflow: hidden !important; }
.sf-primary-btn { min-height: 58px !important; border: 0 !important; font-size: 14px !important; font-weight: 900 !important; }
.sf-secondary-btn { min-height: 48px; border-radius: 26px !important; }
.sf-manual-add-btn { align-self: end; min-height: 44px; }
.sf-table { border: 1px solid var(--sf-border) !important; border-radius: 20px !important; overflow: hidden; }
.sf-table th { font-size: 11px !important; font-weight: 900 !important; letter-spacing: 1px; text-transform: uppercase; }
.sf-preferences { border-radius: 18px !important; }
.sf-status { margin: 15px 5px 0; padding: 12px 15px; border-left: 4px solid; border-radius: 8px; }
.sf-inventory-card { padding: 26px !important; }
.sf-footer { margin-top: 70px; color: var(--sf-muted); text-align: center; font-size: 11px; letter-spacing: 1px; text-transform: uppercase; }
@media (max-width: 700px) {
    .sf-divider { margin-top: 42px !important; padding-top: 24px; }
}
.sf-recipe-list {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr));
    gap: 18px;
}

.sf-recipe-card {
    padding: 22px;
}

.sf-recipe-heading {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
}

.sf-recipe-heading h3 {
    margin: 0;
    color: var(--sf-text);
    font-size: 22px;
}

.sf-recipe-time {
    margin: 2px 0 0;
    color: var(--sf-muted);
    white-space: nowrap;
}

.sf-match {
    margin: 20px 0;
    padding: 14px;
    border-radius: 14px;
    background: var(--sf-surface-2);
}

.sf-match-label {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    color: var(--sf-muted);
}

.sf-match-label strong {
    color: var(--sf-text);
}

.sf-match-track {
    height: 9px;
    margin-top: 10px;
    overflow: hidden;
    border-radius: 99px;
    background: var(--sf-border);
}

.sf-match-track span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: var(--sf-lime);
}

.sf-match p {
    margin: 8px 0 0;
    color: var(--sf-muted);
    font-size: 12px;
}

.sf-recipe-details {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 18px;
    color: var(--sf-text);
}

.sf-recipe-details h4 {
    margin: 0 0 8px;
    color: var(--sf-text);
}

.sf-recipe-details ul,
.sf-recipe-details ol {
    margin: 0;
    padding-left: 20px;
}

.sf-recipe-details li {
    margin: 5px 0;
}

.sf-recipe-metrics {
    margin-top: 18px;
    padding: 16px 20px;
    border: 1px solid var(--sf-border);
    border-radius: 16px;
    background: var(--sf-surface);
}

.sf-recipe-metrics h3 {
    margin: 0 0 10px;
    color: var(--sf-text);
}

.sf-recipe-metrics div {
    display: flex;
    justify-content: space-between;
    gap: 16px;
    padding: 4px 0;
    color: var(--sf-muted);
}

.sf-recipe-metrics strong {
    color: var(--sf-text);
}

@media (max-width: 700px) {
    .sf-recipe-heading { display: block; }
}
"""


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
            primary_hue="green",
            neutral_hue="stone",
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
        with gr.Row(elem_classes=["sf-app-header"]):
            gr.HTML(
                """
                <link rel="stylesheet" href="/sauge/interface.css">
                <div class="sf-logo">
                    <svg viewBox="0 0 32 32" aria-hidden="true">
                        <path d="M27.5 4.5C16 4.8 7.1 8.3 5.2 16.1
                            3.8 21.8 8.2 26 13 24.7
                            21.2 22.5 26.4 14.8 27.5 4.5ZM9 22.8
                            C12.8 17.4 17.3 13.3 23 9.8"
                            fill="none" stroke="currentColor"
                            stroke-linecap="round" stroke-width="2.5"/>
                    </svg>
                    <strong>Smart<span>Finder</span></strong>
                </div>
                """
            )
            user_label = gr.Markdown(
                "Chargement de la session…",
                elem_classes=["sf-user-label"],
            )
            gr.HTML(
                """
                <form action="/auth/logout" method="post" class="sf-logout-form">
                    <button type="submit">
                        Déconnexion
                    </button>
                </form>
                """
            )

        with gr.Tabs(elem_classes=["sf-tabs"]):
            with gr.Tab("Mon frigo"):
                # =========================
                # HERO
                # =========================
                gr.HTML(
                    """
                    <section class="sf-hero">

                        <h1>
                            Ton frigo,<br>
                            <em>plein d’idées.</em>
                        </h1>

                        <p>
                            Ajoute une ou plusieurs photos, vérifie les aliments
                            détectés et découvre ce que tu peux cuisiner.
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
                manual_metadata = gr.State({})

                ingredients_output = gr.Dataframe(
                    headers=[
                        "Aliment",
                        "Quantité",
                        "Maturité",
                        "Vues photo/zone",
                    ],
                    datatype=["str", "number", "str", "str"],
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
                    manual_add_button = gr.Button(
                        "Ajouter à ma liste",
                        elem_classes=["sf-manual-add-btn"],
                    )

                manual_status = gr.Markdown(elem_classes=["sf-status"])

            with gr.Tab("Recettes"):
                # =========================
                # PREFERENCES
                # =========================
                with gr.Column(elem_id="preferences-section"):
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

                    recipe_output = gr.HTML(
                        """
                        <div class="sf-recipe-card">
                            <h3>Tes recettes arrivent ici</h3>
                            <p>Choisis tes préférences puis lance la génération.</p>
                        </div>
                        """,
                        elem_classes=["sf-recipes"],
                    )
            with gr.Tab("Inventaire"):
                # =========================
                # INVENTORY
                # =========================
                gr.HTML(
                    """
                    <div class="sf-divider sf-section-title">
                        <div class="sf-eyebrow">TON INVENTAIRE</div>
                        <h2>Tout ce que tu as confirmé.</h2>
                        <p>
                            Ton inventaire reste disponible sans encombrer
                            ton parcours de génération de recettes.
                        </p>
                    </div>
                    """
                )

                with gr.Group(elem_classes=["sf-inventory-card"]):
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
                return [], "Ajoute au moins une photo.", {}

            analysis = await analyze_photos_detailed(
                chemins,
                detailed=bool(detailed_analysis),
            )
            ingredients = analysis.ingredients
            if not ingredients:
                message = "Aucun ingrédient utilisable n'a été détecté dans les photos."
                if analysis.failures:
                    message += "\n\n⚠️ " + "\n\n".join(analysis.failures)
                return [], message, {}

            ingredient_rows = [
                [
                    item["name"],
                    item.get("quantity"),
                    item.get("maturity"),
                    f"{item['view_count']} vue(s)",
                ]
                for item in ingredients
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

            return ingredient_rows, message, {}

        def ajouter_aliment_manuel(
            ingredient_rows,
            name,
            quantity,
            unit,
            current_manual_metadata,
        ):
            updated_rows, updated_metadata, message, added = _add_manual_ingredient(
                ingredient_rows,
                name,
                quantity,
                unit,
                current_manual_metadata,
            )
            return (
                updated_rows,
                message,
                None if added else name,
                None if added else quantity,
                "" if added else unit,
                updated_metadata,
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
            ],
            outputs=[
                ingredients_output,
                manual_status,
                manual_ingredient_input,
                manual_quantity_input,
                manual_unit_input,
                manual_metadata,
            ],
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
