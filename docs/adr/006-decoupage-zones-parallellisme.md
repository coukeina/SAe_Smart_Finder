# ADR 006 — Découpage des photos et analyse parallèle

## Contexte
- Une photo entière peut masquer de petits aliments ou des détails dans un frigo chargé.
- Plusieurs photos et zones peuvent provoquer un grand nombre d'appels au VLM.
- Les zones qui se chevauchent peuvent signaler plusieurs fois le même aliment.

## Décision
- En analyse détaillée (activée par défaut), conserver chaque photo originale et créer quatre crops d'une grille 2×2 avec environ 15 % de chevauchement.
- Analyser l'image entière et ses crops avec le VLM, en parallèle, derrière un sémaphore limité à trois appels simultanés.
- Réutiliser la validation Pydantic et le mécanisme de nouvelle tentative existants pour chaque appel ; une erreur locale produit un avertissement sans annuler les autres résultats.
- Fusionner les noms avec la normalisation existante des accents, de la casse et des pluriels. Garder une seule entrée, sa quantité maximale observée et le nombre de vues où elle apparaît.
- Si l'utilisateur désactive l'analyse détaillée, analyser uniquement l'image entière de chaque photo.

## Conséquences
- L'analyse détaillée augmente le nombre d'appels VLM et peut prendre plus de temps ; la concurrence reste plafonnée à trois.
- Les quantités ne sont pas additionnées, afin d'éviter le double comptage des aliments visibles dans plusieurs zones.
- Le nombre de vues est un indice de répétition visuelle, pas une probabilité statistique.
- Les crops sont temporaires et les fichiers source ne sont jamais modifiés.
- La fusion, les erreurs partielles et la limite de concurrence sont testées avec un faux client VLM sans réseau.
