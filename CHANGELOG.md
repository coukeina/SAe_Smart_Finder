# Journal des modifications

Ce journal suit le format [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).
Les dates et les étapes ci-dessous proviennent de l'historique Git de `main`.

## [2026-12-10] — ADR, évaluation du VLM et finalisation documentaire

### Ajouté
- Cinq décisions d'architecture (ADR) couvrant PostgreSQL/pgvector, Gradio, Ollama, les contrats JSON et l'architecture en couches.
- Un jeu d'évaluation du VLM avec calcul de métriques.
- Le guide utilisateur et ses captures d'écran.

### Modifié
- La configuration de la base pour l'exécution locale et l'affichage des recettes.
- Les documents de démonstration et de recette.
- La construction de l'image Docker.

## [2026-12-08] — Finalisation du projet

### Modifié
- Étape de finalisation du projet SmartFinder.

## [2026-11-25] — Intégration Ollama

### Ajouté
- Intégration d'OllamaWrapper dans l'interface pour vérifier la connexion au serveur.

## [2026-11-11] — Tests, CI et documentation des sprints

### Ajouté
- Tests adversariaux et de configuration.
- CI avec couverture et outils de pré-commit.
- Documentation des sprints 01 à 03 et protocoles de démonstration et de recette.

## [2026-11-10] — Documentation initiale

### Ajouté
- Histoires utilisateur, documentation d'architecture et guide de contribution.

## [2026-10-21] — Recherche sémantique et inventaire

### Ajouté
- Recherche de recettes avec PostgreSQL et pgvector.
- Inventaire persistant avec confirmation des ingrédients.

## [2026-10-02] — Interface Gradio

### Modifié
- Parcours d'analyse des ingrédients et interface Gradio.

## [2026-09-29] — Suggestions de recettes

### Ajouté
- Génération et suggestion de recettes à partir d'une image.

## [2026-09-22] — Détection VLM

### Ajouté
- Détection des ingrédients à partir d'une image avec le modèle VLM.
