# Smart Recipe & Inventory Manager

[![CI](https://github.com/coukeina/SAe_Smart_Finder/actions/workflows/ci.yml/badge.svg)](https://github.com/coukeina/SAe_Smart_Finder/actions/workflows/ci.yml)
![Python Version](https://img.shields.io/badge/python-3.12%2B-blue)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Application web destinée à réduire le gaspillage alimentaire en analysant le contenu d'un réfrigérateur ou d'un placard à partir d'une photo, puis en suggérant des recettes adaptées aux ingrédients disponibles.

## Demo

[regarder la video](docs/demovideo.mp4)
## Fonctionnalités

- Détection automatique des ingrédients à partir d'une image
- Analyse de l'inventaire et suivi des stocks
- Propositions de recettes adaptées aux produits disponibles
- Support du serveur Ollama de l'IUT
- Stockage PostgreSQL avec extension `pgvector`
- Interface web avec Gradio
- Comptes utilisateurs et inventaires privés
- Persistance des données, de la base et du vector store via Docker

## Stack technique

- Python 3.12
- FastAPI
- Gradio
- Ollama
- PostgreSQL 16 avec `pgvector`
- Docker / Docker Compose

## Prérequis

- Docker Engine
- Docker Compose
- Git

## Documentation

- [Guide utilisateur](docs/guide_utilisateur.md)
- [Index de la documentation](docs/README.md)

## Limites connues

- Un aliment peut ne pas être détecté sur une photo.
- Les quantités détectées sont approximatives et doivent être vérifiées.
- Les colonnes Unité, Maturité et Confiance affichent souvent `null` si ces informations ne sont pas reconnues.
- Un titre de recette peut parfois être répétitif ; relancez « ✦ Trouver mes recettes » pour générer une nouvelle proposition.

## Démarrage rapide

1. Cloner le dépôt :

```bash
git clone https://github.com/coukeina/SAe_Smart_Finder.git
cd SAe_Smart_Finder
```

2. Créer le fichier de configuration local :

```bash
cp .env.example .env
```

Le fichier `.env.example` utilise `DB_HOST=localhost` et `DB_PORT=15432`
pour lancer l'application depuis l'hôte. Dans Docker Compose, le conteneur
`app` utilise automatiquement `DB_HOST=pg` et `DB_PORT=5432`. Avant de démarrer,
remplacez `SECRET_KEY` par une clé aléatoire (par exemple générée avec
`python -c "import secrets; print(secrets.token_urlsafe(32))"`).

3. Choisir le mode de lancement :

   - **Docker Compose** — démarrer PostgreSQL et l'application :

     ```bash
     docker compose up --build
     ```

     L'interface est disponible à `http://localhost:7860`.

   - **Application hors Docker** — démarrer PostgreSQL, installer le projet
     et lancer le serveur web sur l'hôte :

     ```bash
     docker compose up -d pg
     python -m pip install -e .
     python -m smart_recipe_inventory_manager.web_app
     ```

Le serveur Ollama de l'IUT est configuré par défaut à
`http://10.22.28.190:11434`.

## Authentification et inventaires privés

Au premier accès, créez un compte depuis l'onglet **Inscription**, puis
connectez-vous. Chaque inventaire est associé au compte connecté et n'est
visible que par celui-ci. Le bouton **Déconnexion** ferme la session.
Les mots de passe sont stockés sous forme de hash scrypt ; la clé de signature
des cookies de session doit rester privée dans `.env` et ne doit pas être
commise. La migration PostgreSQL des comptes et de la colonne `user_id` est
appliquée automatiquement au démarrage de l'application.

La page « Mot de passe oublié » permet de générer un lien de réinitialisation
temporaire, valable 30 minutes. Comme aucun service d'envoi d'email n'est
configuré, l'application affiche le lien dans la page de confirmation.

4. Importer et indexer les recettes si nécessaire :

   ```bash
   python scripts/import_recipes.py
   python scripts/index_recipe_embeddings.py
   ```

## Organisation du dépôt

```
SAe_Smart_Finder/
├── src/
│   ├── smart_recipe_inventory_manager/
│   │   ├── config.py               # Configuration Pydantic
│   │   ├── ui_gradio.py            # Interface Gradio principale
│   │   ├── ollama_client/          # Adaptateurs Ollama (VLM/LLM/Embedding)
│   │   ├── service/                # Couche d'orchestration métier
│   │   └── storage/                # Repositories PostgreSQL/pgvector
│   └── ...
│
├── tests/                           # Suite de tests, couverture minimale de 80 % imposée par la CI
│   ├── test_level_one_contracts.py  # Tests contrats de niveau 1
│   ├── test_inventory.py           # Tests inventaire
│   └── ...
│
├── scripts/                         # Utilitaires de données
│   ├── import_recipes.py            # Import JSON → PostgreSQL
│   └── index_recipe_embeddings.py   # Indexation vectorielle
│
├── docs/                            # Documentation complète
│   ├── README.md                    # Index de la documentation
│   ├── guide_utilisateur.md         # Guide pas à pas pour les utilisateurs
│   ├── img/                         # Captures d'écran du guide utilisateur
│   ├── user_stories.md              # 8 histoires utilisateur HU01-HU08
│   ├── architecture.md              # Architecture en couches
│   ├── adr/                          # Décisions d'architecture
│   ├── demo.md                      # Guide de présentation
│   ├── monitoring/                  # Rapports de sprint
│   └── ...
│
├── database/                        # Initialiseur PostgreSQL
│   └── init.sql
│
├── docker/                          # Dockerfile Python 3.12 slim
├── data/                            # Référentiel de recettes JSON
├── evals/                           # Jeu d'évaluation du VLM et rapport
│   ├── README.md
│   ├── dataset.json
│   └── run_vlm_eval.py
├── .env.example                     # Exemple de configuration locale
├── .github/workflows/ci.yml         # CI avec tests, linting, coverage ≥80%
├── CONTRIBUTING.md                  # Guide de contribution
└── README.md                        # Ce fichier
```

Les décisions sont détaillées dans les [ADR](docs/adr/).

## Fonctionnement

- **Détection VLM** : Utilise `qwen3-vl:8b-instruct` sur le serveur Ollama IUT pour analyser les photos et identifier les ingrédients.
- **Recherche sémantique** : Recherche vectorielle via `pgvector` et `embeddinggemma` pour les suggestions pertinentes.
- **Génération de recettes** : Utilise `gemma4:26b` sur le serveur Ollama IUT avec des contrats JSON stricts pour éviter les hallucinations.
- **Inventaire** : Gestion persistante via PostgreSQL avec suivi des stocks.

## Test et validation

```bash
# Tests unitaires avec couverture
coverage run -m pytest
coverage report -m --fail-under=80

# Linting et formatage
ruff check src/ tests/
ruff format --check src/ tests/
```

La CI exécute la suite de tests avec une couverture minimale de 80 % imposée par la CI.

## Notes de version

- Version 0.1.0 – Preuve de concept anti-gaspillage alimentée par l'IA
- Livrable SAE : documentation complète en français, tests unitaires étendus et pipelines CI/CD matures.

## Cibles du projet

- **Documentation** : 8 histoires utilisateur HU01-HU08, architecture complète, 3 sprints techniques, guides de présentation et de recette.
- **Tests** : Suite de tests unitaires couvrant les contrats d'API et les flux métier.
- **CI/CD** : Tests, linting et formatage automatisés avec couverture >=80%, infrastructure Docker Compose avec PostgreSQL + pgvector + Ollama.
- **IA locale** : Serveur Ollama IUT (`qwen3-vl:8b-instruct`, `gemma4:26b`, `embeddinggemma:latest`) sans appel API cloud.
- **Validation** : Tests adversariaux, gestion des erreurs, contrats Pydantic stricts pour prévenir les hallucinations de l'IA.

## Contributions

Voir [CONTRIBUTING.md](CONTRIBUTING.md) pour les directives de contribution, la stratégie de branches et le workflow de PR.

---
*Projet réalisé dans le cadre de la SAE Smart Recipe & Inventory Manager (AntiGaspillage). Toutes les améliorations d'IA sont exécutées localement via Ollama pour préserver la vie privée et éviter les coûts externes.*
