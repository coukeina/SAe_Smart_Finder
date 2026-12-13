# SmartFinder Admin

Extension autonome. Aucun fichier du SmartFinder existant n'est requis ou modifié.

## Installation locale

```powershell
cd admin
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Remplacer `SECRET_KEY` dans `.env` par la valeur générée, puis :

```powershell
python app.py
```

Ouvrir http://127.0.0.1:5001

Le premier compte créé devient administrateur. La base SQLite est créée dans `instance/admin.db`.

## Sauvegarde
Copier `instance/admin.db` lorsque l'application est arrêtée.

## Retour arrière
Supprimer le dossier `admin/` ou revenir à la branche précédente. Aucun fichier SmartFinder existant n'est modifié.
