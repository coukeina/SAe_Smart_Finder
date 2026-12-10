# ADR 004 — Contrats JSON stricts et ingrédients vérifiés

## Contexte
- Les réponses des modèles sont des entrées non fiables pour l'application.
- Une recette ne doit pas introduire d'aliments absents de la photo validée.
- Les consommateurs métier attendent des structures stables.

## Décision
- Définir les schémas de détection et de recette avec Pydantic.
- Interdire les champs inattendus avec `extra="forbid"`.
- Demander au VLM un JSON conforme au schéma `IngredientDetection`.
- Valider les réponses du LLM avec `GeneratedRecipes`.
- Comparer chaque ingrédient généré aux ingrédients détectés normalisés.
- Rejeter explicitement toute recette contenant un ingrédient non détecté.

## Conséquences
- Les réponses invalides deviennent des erreurs explicites, pas des résultats affichés.
- Les accents et pluriels sont normalisés pour la vérification d'appartenance.
- Les contrats Pydantic documentent les formes acceptées par les services.
- Les modèles doivent respecter des sorties JSON strictes pour être exploités.
