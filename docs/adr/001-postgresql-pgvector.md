# ADR 001 — PostgreSQL et pgvector pour la recherche sémantique

## Contexte
- Les recettes, leurs ingrédients et l'inventaire sont des données liées.
- Le dépôt utilise PostgreSQL 16 via Docker Compose.
- La recherche de recettes combine les ingrédients disponibles et leur similarité.

## Décision
- Stocker recettes et inventaire dans PostgreSQL.
- Activer l'extension `pgvector` dans `database/init.sql`.
- Persister les vecteurs dans `recipe_embeddings` en `VECTOR(768)`.
- Comparer les vecteurs par distance cosinus dans le repository de recettes.
- Utiliser un index HNSW pour accélérer la recherche vectorielle.

## Conséquences
- Les jointures SQL combinent ingrédients, couverture et proximité sémantique.
- Le modèle d'embedding doit produire des vecteurs de 768 dimensions.
- PostgreSQL et l'extension pgvector sont requis pour exécuter l'application.
- Le schéma reste relationnel pour les données métier et vectoriel pour la recherche.
