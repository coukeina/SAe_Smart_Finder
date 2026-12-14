import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash, generate_password_hash

from ..storage.base import get_connection, log_database_error

RESET_TOKEN_TTL = timedelta(minutes=30)


class AuthError(ValueError):
    """Raised when an authentication operation cannot be completed."""


@dataclass(frozen=True)
class User:
    id: int
    first_name: str
    last_name: str
    email: str
    role: str

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _normalize_email(email: str) -> str:
    return email.strip().casefold()


def _user_from_row(row: dict[str, object] | None) -> User | None:
    if row is None:
        return None
    return User(
        id=int(row["id"]),
        first_name=str(row["first_name"]),
        last_name=str(row["last_name"]),
        email=str(row["email"]),
        role=str(row["role"]),
    )


def get_user(user_id: int | str) -> User | None:
    try:
        normalized_id = int(user_id)
    except (TypeError, ValueError):
        return None
    if normalized_id <= 0:
        return None

    try:
        with (
            get_connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                SELECT id, first_name, last_name, email, role
                FROM users
                WHERE id = %s
                """,
                (normalized_id,),
            )
            return _user_from_row(cursor.fetchone())
    except psycopg.Error as exc:
        log_database_error("le chargement d'un utilisateur", exc)
        raise AuthError("Impossible de charger le compte utilisateur.") from exc


def register(
    first_name: str,
    last_name: str,
    email: str,
    password: str,
) -> User:
    first_name = first_name.strip()
    last_name = last_name.strip()
    email = _normalize_email(email)
    if not first_name or not last_name:
        raise AuthError("Le prénom et le nom sont obligatoires.")
    if not email or "@" not in email:
        raise AuthError("Adresse email invalide.")
    if len(password) < 8:
        raise AuthError("Le mot de passe doit contenir au moins 8 caractères.")

    password_hash = generate_password_hash(password, method="scrypt")
    try:
        with (
            get_connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                INSERT INTO users (first_name, last_name, email, password_hash, role)
                VALUES (%s, %s, %s, %s, 'user')
                ON CONFLICT (email) DO NOTHING
                RETURNING id, first_name, last_name, email, role
                """,
                (first_name, last_name, email, password_hash),
            )
            row = cursor.fetchone()
            if row is None:
                raise AuthError("Un compte existe déjà avec cette adresse email.")
            user = _user_from_row(row)
            if user is None:
                raise AuthError("Le compte n'a pas pu être créé.")
            return user
    except psycopg.Error as exc:
        log_database_error("l'inscription d'un utilisateur", exc)
        raise AuthError("Impossible de créer le compte utilisateur.") from exc


def authenticate(email: str, password: str) -> User | None:
    normalized_email = _normalize_email(email)
    try:
        with (
            get_connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                SELECT id, first_name, last_name, email, role, password_hash
                FROM users
                WHERE email = %s
                """,
                (normalized_email,),
            )
            row = cursor.fetchone()
    except psycopg.Error as exc:
        log_database_error("l'authentification d'un utilisateur", exc)
        raise AuthError("Impossible de vérifier les identifiants.") from exc

    if row is None or not check_password_hash(row["password_hash"], password):
        return None
    return _user_from_row(row)


def create_password_reset_token(email: str) -> str | None:
    normalized_email = _normalize_email(email)
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(UTC) + RESET_TOKEN_TTL

    try:
        with (
            get_connection() as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(
                """
                UPDATE users
                SET reset_token_hash = %s, reset_token_expires_at = %s
                WHERE email = %s
                RETURNING id
                """,
                (digest, expires_at, normalized_email),
            )
            if cursor.fetchone() is None:
                return None
    except psycopg.Error as exc:
        log_database_error("la création d'un lien de réinitialisation", exc)
        raise AuthError("Impossible de créer le lien de réinitialisation.") from exc
    return token


def reset_password(token: str, password: str) -> None:
    if len(password) < 8:
        raise AuthError("Le mot de passe doit contenir au moins 8 caractères.")
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()

    try:
        with (
            get_connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                SELECT id, reset_token_expires_at
                FROM users
                WHERE reset_token_hash = %s
                """,
                (digest,),
            )
            row = cursor.fetchone()
            if row is None or row["reset_token_expires_at"] is None:
                raise AuthError("Lien de réinitialisation invalide.")

            expires_at = row["reset_token_expires_at"]
            if isinstance(expires_at, str):
                try:
                    expires_at = datetime.fromisoformat(expires_at)
                except ValueError as exc:
                    raise AuthError("Lien de réinitialisation invalide.") from exc
            if expires_at < datetime.now(UTC):
                raise AuthError("Ce lien a expiré.")

            cursor.execute(
                """
                UPDATE users
                SET password_hash = %s,
                    reset_token_hash = NULL,
                    reset_token_expires_at = NULL
                WHERE id = %s
                """,
                (
                    generate_password_hash(password, method="scrypt"),
                    row["id"],
                ),
            )
    except psycopg.Error as exc:
        log_database_error("la réinitialisation d'un mot de passe", exc)
        raise AuthError("Impossible de réinitialiser le mot de passe.") from exc
