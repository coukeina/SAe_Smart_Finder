import hashlib
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from werkzeug.security import check_password_hash, generate_password_hash

from smart_recipe_inventory_manager.auth import (
    AuthError,
    User,
    authenticate,
    create_password_reset_token,
    register,
)
from smart_recipe_inventory_manager.web_app import create_app


def _mock_connection(cursor: MagicMock) -> MagicMock:
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.cursor.return_value.__enter__.return_value = cursor
    return connection


class AuthServiceTests(unittest.TestCase):
    def test_register_normalizes_email_and_hashes_password(self) -> None:
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "id": 3,
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "ada@example.com",
            "role": "user",
        }
        with patch(
            "smart_recipe_inventory_manager.auth.service.get_connection",
            return_value=_mock_connection(cursor),
        ):
            user = register(" Ada ", " Lovelace ", " ADA@EXAMPLE.COM ", "password1")

        self.assertEqual(user.email, "ada@example.com")
        query_args = cursor.execute.call_args.args[1]
        self.assertEqual(query_args[:3], ("Ada", "Lovelace", "ada@example.com"))
        self.assertNotEqual(query_args[3], "password1")
        self.assertTrue(check_password_hash(query_args[3], "password1"))
        self.assertTrue(query_args[3].startswith("scrypt:"))

    def test_register_rejects_duplicate_and_short_password(self) -> None:
        cursor = MagicMock()
        cursor.fetchone.return_value = None
        with patch(
            "smart_recipe_inventory_manager.auth.service.get_connection",
            return_value=_mock_connection(cursor),
        ):
            with self.assertRaisesRegex(AuthError, "existe déjà"):
                register("Ada", "Lovelace", "ada@example.com", "password1")
            with self.assertRaisesRegex(AuthError, "8 caractères"):
                register("Ada", "Lovelace", "new@example.com", "short")

        self.assertEqual(cursor.execute.call_count, 1)

    def test_authenticate_rejects_wrong_password(self) -> None:
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "id": 3,
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "ada@example.com",
            "role": "user",
            "password_hash": generate_password_hash("correctpass", method="scrypt"),
        }
        with patch(
            "smart_recipe_inventory_manager.auth.service.get_connection",
            return_value=_mock_connection(cursor),
        ):
            self.assertIsNone(authenticate("ADA@example.com", "wrongpass"))

        self.assertEqual(
            cursor.execute.call_args.args[1],
            ("ada@example.com",),
        )

    def test_reset_token_is_hashed_and_expires(self) -> None:
        cursor = MagicMock()
        cursor.fetchone.return_value = (3,)
        with patch(
            "smart_recipe_inventory_manager.auth.service.get_connection",
            return_value=_mock_connection(cursor),
        ):
            token = create_password_reset_token("ada@example.com")

        self.assertIsNotNone(token)
        digest, expires_at, email = cursor.execute.call_args.args[1]
        self.assertEqual(digest, hashlib.sha256(token.encode()).hexdigest())
        self.assertEqual(email, "ada@example.com")
        self.assertGreater(expires_at, datetime.now(UTC))
        self.assertLessEqual(expires_at, datetime.now(UTC) + timedelta(minutes=31))


class AuthWebTests(unittest.TestCase):
    def test_app_redirects_to_login_and_protects_gradio_without_session(self) -> None:
        app = create_app("test-secret-key", run_migrations=False)
        with TestClient(app) as client:
            self.assertEqual(
                client.get("/", follow_redirects=False).headers["location"], "/auth"
            )
            page = client.get("/auth")
            self.assertEqual(page.status_code, 200)
            self.assertIn("Inscription", page.text)
            self.assertIn("Connexion", page.text)
            self.assertEqual(client.get("/app/").status_code, 401)

    def test_login_does_not_create_session_for_invalid_password(self) -> None:
        app = create_app("test-secret-key", run_migrations=False)
        with (
            patch(
                "smart_recipe_inventory_manager.web_app.authenticate", return_value=None
            ),
            TestClient(app) as client,
        ):
            response = client.post(
                "/auth/login",
                data={"email": "ada@example.com", "password": "wrongpass"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("incorrect", response.text)
        self.assertNotIn("session", client.cookies)

    def test_login_grants_access_and_logout_revokes_it(self) -> None:
        app = create_app("test-secret-key", run_migrations=False)
        user = User(3, "Ada", "Lovelace", "ada@example.com", "user")
        with (
            patch(
                "smart_recipe_inventory_manager.web_app.authenticate", return_value=user
            ),
            patch("smart_recipe_inventory_manager.web_app.get_user", return_value=user),
            TestClient(app) as client,
        ):
            login_response = client.post(
                "/auth/login",
                data={"email": "ada@example.com", "password": "password1"},
                follow_redirects=False,
            )
            self.assertEqual(login_response.status_code, 303)
            self.assertEqual(client.get("/app/").status_code, 200)

            logout_response = client.post("/auth/logout", follow_redirects=False)
            self.assertEqual(logout_response.status_code, 303)
            self.assertEqual(client.get("/app/").status_code, 401)
