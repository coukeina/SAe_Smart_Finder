# ADR 005 — Architecture en couches

## Contexte
- L'application combine interface, règles métier, accès aux données et IA.
- Les tests remplacent les adaptateurs et repositories selon le besoin.
- La configuration est centralisée dans `config.py`.

## Décision
- Séparer l'interface dans `ui_gradio.py`.
- Regrouper orchestration et validation métier dans `service/`.
- Isoler PostgreSQL et les requêtes dans `storage/`.
- Encapsuler le transport Ollama et ses modèles dans `ollama_client/`.
- Faire transiter le parcours photo-recettes par la couche service.

## Conséquences
- Les règles métier restent indépendantes de la présentation Gradio.
- Les repositories et clients peuvent être simulés dans les tests unitaires.
- La configuration et les erreurs sont gérées à la frontière des composants.
- Le contrôle de connexion Ollama de l'interface conserve un adaptateur dédié.
