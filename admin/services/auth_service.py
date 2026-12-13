import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_connection


class User(UserMixin):
    def __init__(self, user_id, first_name, last_name, email, role):
        self.id = str(user_id)
        self.first_name = first_name
        self.last_name = last_name
        self.email = email
        self.role = role

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def is_admin(self):
        return self.role == "admin"


def _user(row):
    if row is None:
        return None
    return User(row["id"], row["first_name"], row["last_name"], row["email"], row["role"])


def get_user_by_id(user_id):
    with get_connection() as c:
        row = c.execute(
            "SELECT id, first_name, last_name, email, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return _user(row)


def register_user(first_name, last_name, email, password):
    first_name = first_name.strip()
    last_name = last_name.strip()
    email = email.strip().lower()
    if not first_name or not last_name:
        return False, "Le prénom et le nom sont obligatoires."
    if not email or "@" not in email:
        return False, "Adresse email invalide."
    if len(password) < 8:
        return False, "Le mot de passe doit contenir au moins 8 caractères."
    with get_connection() as c:
        if c.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            return False, "Un compte existe déjà avec cette adresse email."
        total = c.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        role = "admin" if total == 0 else "user"
        cur = c.execute(
            "INSERT INTO users(first_name,last_name,email,password_hash,role) VALUES(?,?,?,?,?)",
            (first_name, last_name, email, generate_password_hash(password, method="scrypt"), role),
        )
        uid = cur.lastrowid
    return True, get_user_by_id(uid)


def authenticate_user(email, password):
    with get_connection() as c:
        row = c.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        return None
    return _user(row)


def create_password_reset_token(email):
    email = email.strip().lower()
    with get_connection() as c:
        row = c.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            return None
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        c.execute(
            "UPDATE users SET reset_token_hash=?, reset_token_expires_at=? WHERE id=?",
            (digest, expires, row["id"]),
        )
    return token


def reset_password(token, password):
    if len(password) < 8:
        return False, "Le mot de passe doit contenir au moins 8 caractères."
    digest = hashlib.sha256(token.encode()).hexdigest()
    with get_connection() as c:
        row = c.execute(
            "SELECT id, reset_token_expires_at FROM users WHERE reset_token_hash = ?",
            (digest,),
        ).fetchone()
        if row is None or not row["reset_token_expires_at"]:
            return False, "Lien de réinitialisation invalide."
        try:
            expires = datetime.fromisoformat(row["reset_token_expires_at"])
        except ValueError:
            return False, "Lien de réinitialisation invalide."
        if expires < datetime.now(timezone.utc):
            return False, "Ce lien a expiré."
        c.execute(
            "UPDATE users SET password_hash=?, reset_token_hash=NULL, reset_token_expires_at=NULL WHERE id=?",
            (generate_password_hash(password, method="scrypt"), row["id"]),
        )
    return True, "Mot de passe modifié."
