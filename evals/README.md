# Évaluation du VLM

Le jeu `dataset.json` contient des noms d'images et les ingrédients attendus.
Ajoutez les trois photos correspondantes dans `evals/images/` avant de lancer
l'évaluation. Les fichiers d'image sont à fournir par l'équipe.

Depuis la racine du dépôt, après avoir installé le projet et configuré `.env` :

```bash
python evals/run_vlm_eval.py
```

Le script appelle `analyze_photo` pour chaque image, compare les ingrédients
détectés aux annotations et écrit les résultats par image et globaux dans
`evals/report.md`. Précision et rappel sont calculés sur les noms normalisés
(casse et accents ignorés) ; les doublons ne comptent qu'une fois.
Les images manquantes ou les entrées mal formées provoquent une erreur explicite.
