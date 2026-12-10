# ADR 003 — Ollama de l'IUT via API REST

## Contexte
- L'analyse d'image, la génération de recettes et les embeddings utilisent des modèles distincts.
- Le transport commun est implémenté avec HTTPX dans `ollama_client/base.py`.
- Le service vise le serveur Ollama de l'IUT, sans intégrer le serveur au dépôt.

## Décision
- Appeler Ollama par HTTP REST depuis les adaptateurs VLM, LLM et embedding.
- Utiliser les routes `/api/chat`, `/api/generate` et `/api/embed`.
- Rendre l'adresse et les modèles configurables par variables d'environnement.
- Le cadrage cite `gemma4:12b`, `qwen3-vl:instruct` et `embeddinggemma`.
- Les valeurs par défaut réellement présentes sont `gemma4:26b`,
  `qwen3-vl:8b-instruct` et `embeddinggemma:latest`.

## Conséquences
- Les appels restent remplaçables et testables sans accès réseau réel.
- Le serveur IUT doit être joignable depuis l'environnement de lancement.
- Les modèles disponibles doivent correspondre aux tags configurés.
- L'écart entre tags demandés et valeurs par défaut doit être confirmé avant déploiement.
