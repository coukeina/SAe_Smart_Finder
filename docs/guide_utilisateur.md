# Guide utilisateur SmartFinder

Ce guide accompagne une personne qui découvre SmartFinder, de l'ajout d'une
photo jusqu'à la consultation de son inventaire.

## 1. Démarrer l'application

Si l'application n'est pas déjà démarrée, ouvrez un terminal à la racine du
dépôt et lancez les services avec Docker Compose :

```powershell
docker compose up --build -d
```

Ouvrez ensuite [http://localhost:7860](http://localhost:7860) dans votre
navigateur. Si la page ne s'ouvre pas, consultez la FAQ à la fin de ce guide.

## 2. Créer un compte et se connecter

À la première visite, choisissez l'onglet **Inscription** et renseignez votre
prénom, votre nom, votre adresse email et un mot de passe d'au moins
8 caractères. Les visites suivantes, utilisez l'onglet **Connexion**.
Chaque compte dispose de son propre inventaire. Le nom du compte connecté
apparaît dans l'en-tête ; cliquez sur **Déconnexion** pour fermer la session.

Pour réinitialiser un mot de passe oublié, ouvrez le lien correspondant depuis
la page de connexion. Le lien temporaire affiché sur la page de confirmation
expire au bout de 30 minutes.

## 3. Naviguer dans l'application

L'en-tête affiche le logo SmartFinder, le nom du compte connecté et le bouton
**Déconnexion**. Les trois onglets organisent l'application : **Mon frigo**
pour les photos et ingrédients, **Recettes** pour les préférences et résultats,
et **Inventaire** pour les aliments enregistrés.

![Page d'accueil SmartFinder](img/01_accueil.png)

*Accueil de l'application.*

## 4. Ajouter une ou plusieurs photos

Dans l'onglet **Mon frigo**, déposez une image de votre réfrigérateur, placard ou
directement de vos aliments. Vous pouvez aussi importer plusieurs photos.
Une image nette, bien éclairée et cadrée sur les aliments facilite leur
reconnaissance.

![Exemple de photo de fruits](img/02_photo.png)

*Exemple d'image à analyser.*

## 5. Analyser et vérifier les ingrédients

L'option « Analyse détaillée » est activée par défaut. SmartFinder analyse
chaque photo entière ainsi que quatre zones qui se chevauchent ; décochez-la
pour conserver une analyse de chaque photo entière uniquement. Les analyses de
zones sont parallèles, avec au plus trois appels VLM simultanés. Si une zone
échoue, les autres résultats restent disponibles et un avertissement s'affiche.

Cliquez sur « Analyser ma photo ». SmartFinder fusionne les détections en une
seule ligne par aliment. La quantité affichée est la quantité maximale observée,
pas la somme des zones ; « Vues photo/zone » indique le nombre de vues où
l'aliment a été reconnu. Vérifiez les noms et les quantités ; vous pouvez
corriger les cellules avant de continuer. La maturité peut apparaître à `null`
si elle n'a pas pu être déterminée.

![Analyse de la photo et latence VLM](img/03_analyse.png)

*Exemple de résultat d'analyse et de temps de traitement.*

![Tableau des ingrédients détectés](img/04_ingredients.png)

*Les ingrédients détectés peuvent être vérifiés avant de poursuivre.*

## 6. Choisir ses préférences

Ouvrez l'onglet **Recettes**. Indiquez le nombre de personnes et le temps
disponible, puis ajoutez une envie particulière si vous le souhaitez (par
exemple « végétarien » ou « épicé »). Cliquez sur « ✦ Trouver mes recettes »
pour lancer la génération.

![Préférences de recettes](img/05_preferences.png)

*Choix du nombre de personnes, du temps et d'une envie particulière.*

## 7. Lire les recettes

Chaque recette apparaît dans une carte avec son temps de préparation, ses
ingrédients et ses étapes. La barre de correspondance indique le pourcentage
d'ingrédients de la recette présents dans la liste du frigo. Vérifiez que les
ingrédients vous conviennent avant de cuisiner.

![Deux recettes avec leurs ingrédients, étapes et métriques](img/06_recettes.png)

*Deux recettes proposées à partir des ingrédients détectés.*

Le bloc « Métriques » présente des informations techniques sur le temps de
génération, le nombre de tokens, le débit et le score de proximité ; vous
pouvez l'ignorer pour cuisiner.

## 8. Gérer son inventaire

Dans l'onglet **Inventaire**, cliquez sur « ＋ Ajouter les ingrédients détectés »
pour enregistrer les ingrédients actuellement affichés. L'application confirme
l'action avec le message « Inventaire confirmé : N ingrédient(s) enregistré(s). »
et affiche le tableau « Inventaire enregistré ».

![Inventaire enregistré](img/07_inventaire.png)

*Exemple d'inventaire après confirmation.*

Les colonnes Unité, Maturité et Confiance affichent `null` lorsque l'IA n'a pas
renseigné ces informations. La valeur `true` dans la colonne Confirmé signifie
que l'ingrédient a été validé et enregistré. L'inventaire est conservé d'une
visite à l'autre ; si un aliment est déjà présent, sa quantité et ses autres
informations sont mises à jour plutôt que de créer un doublon.

## 9. Questions fréquentes

| Message ou situation | Que faire ? |
|---|---|
| « Aucune image sélectionnée. Ajoutez une photo puis réessayez. » | Ajoutez une photo avant de lancer l'analyse. |
| « La photo n'a pas pu être lue. Choisissez un autre fichier. » | Sélectionnez une autre image et réessayez. |
| « Le service Ollama est inaccessible. Vérifiez qu'il est démarré, puis réessayez. » | Vérifiez la connexion au serveur Ollama, puis relancez l'action. |
| « Le modèle n'a pas renvoyé une réponse exploitable. Réessayez. » | Relancez l'analyse ou la génération. Si le message revient, demandez de l'aide à la personne qui gère l'application. |
| « Impossible d'enregistrer l'inventaire dans PostgreSQL. » | Vérifiez que la base de données est démarrée, puis réessayez. |
| Les colonnes Unité / Maturité / Confiance affichent `null` | L'IA n'a pas renseigné ces informations ; cela n'empêche pas de vérifier et confirmer l'ingrédient. |
| Le port 7860 est déjà utilisé | Fermez l'autre processus Gradio ou l'application Docker qui utilise ce port, ou changez `GRADIO_PORT`, puis relancez l'application. |
| Un titre de recette est étrange ou répétitif | Relancez « ✦ Trouver mes recettes » pour obtenir une nouvelle proposition. |

## 10. Petit glossaire

- **Ingrédient détecté** : aliment que SmartFinder a reconnu sur la photo.
- **Maturité** : indication du degré de maturité d'un aliment, si l'information
  est visible.
- **Inventaire** : liste des aliments que vous avez confirmés et enregistrés.
- **Métriques** : informations techniques sur le fonctionnement de la recherche
  et de la génération ; elles ne sont pas nécessaires pour suivre une recette.
