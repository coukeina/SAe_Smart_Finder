# ADR 002 — Gradio pour l'interface utilisateur

## Contexte
- Le projet est une application Python destinée à analyser des photos d'aliments.
- Le parcours présente l'analyse, la correction, les recettes et l'inventaire.
- Les callbacks doivent appeler directement les services Python du projet.

## Décision
- Construire l'interface web avec Gradio dans `ui_gradio.py`.
- Définir les sections et composants dans `build_demo()`.
- Relier les actions utilisateur aux fonctions asynchrones et métier existantes.
- Démarrer l'interface par le point d'entrée du module Gradio.

## Conséquences
- L'interface et les règles métier partagent les mêmes types Python.
- Les composants et leurs événements sont décrits dans le code, sans frontend séparé.
- Le déploiement expose l'application sur le port 7860 dans Compose.
- Les tests peuvent construire la démo et inspecter sa configuration.
