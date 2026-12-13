from database import get_connection


def init_client_tables():
    """Crée les tables liées aux clients si elles n'existent pas."""
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                email TEXT,
                phone TEXT,
                address TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS client_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (client_id)
                    REFERENCES clients(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_clients_name
            ON clients(last_name, first_name);

            CREATE INDEX IF NOT EXISTS idx_clients_email
            ON clients(email);
            """
        )


def get_clients(search="", sort="newest"):
    """
    Retourne la liste des clients.

    search :
        recherche dans prénom, nom, email,
        téléphone et adresse.

    sort :
        newest
        oldest
        name_asc
        name_desc
    """

    search = (search or "").strip()

    query = """
        SELECT *
        FROM clients
    """

    params = []

    if search:
        value = f"%{search}%"

        query += """
            WHERE first_name LIKE ?
               OR last_name LIKE ?
               OR email LIKE ?
               OR phone LIKE ?
               OR address LIKE ?
        """

        params.extend(
            [
                value,
                value,
                value,
                value,
                value,
            ]
        )

    allowed_sorts = {
        "newest": "created_at DESC, id DESC",
        "oldest": "created_at ASC, id ASC",
        "name_asc": "last_name ASC, first_name ASC",
        "name_desc": "last_name DESC, first_name DESC",
    }

    order_by = allowed_sorts.get(
        sort,
        allowed_sorts["newest"],
    )

    query += f" ORDER BY {order_by}"

    with get_connection() as connection:
        return connection.execute(
            query,
            params,
        ).fetchall()


def get_client(client_id):
    """Retourne un client à partir de son ID."""

    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM clients
            WHERE id = ?
            """,
            (client_id,),
        ).fetchone()


def add_history(connection, client_id, action, details=""):
    """Ajoute une ligne dans l'historique du client."""

    connection.execute(
        """
        INSERT INTO client_history (
            client_id,
            action,
            details
        )
        VALUES (?, ?, ?)
        """,
        (
            client_id,
            action,
            details,
        ),
    )


def create_client(
    first_name,
    last_name,
    email="",
    phone="",
    address="",
    notes="",
):
    """Crée un nouveau client."""

    first_name = (first_name or "").strip()
    last_name = (last_name or "").strip()
    email = (email or "").strip().lower()
    phone = (phone or "").strip()
    address = (address or "").strip()
    notes = (notes or "").strip()

    if not first_name:
        return False, "Le prénom est obligatoire."

    if not last_name:
        return False, "Le nom est obligatoire."

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO clients (
                first_name,
                last_name,
                email,
                phone,
                address,
                notes
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                first_name,
                last_name,
                email,
                phone,
                address,
                notes,
            ),
        )

        client_id = cursor.lastrowid

        add_history(
            connection,
            client_id,
            "Création",
            "Fiche client créée.",
        )

    return True, client_id


def update_client(
    client_id,
    first_name,
    last_name,
    email="",
    phone="",
    address="",
    notes="",
):
    """Modifie un client existant."""

    first_name = (first_name or "").strip()
    last_name = (last_name or "").strip()
    email = (email or "").strip().lower()
    phone = (phone or "").strip()
    address = (address or "").strip()
    notes = (notes or "").strip()

    if not first_name:
        return False, "Le prénom est obligatoire."

    if not last_name:
        return False, "Le nom est obligatoire."

    with get_connection() as connection:
        existing = connection.execute(
            """
            SELECT *
            FROM clients
            WHERE id = ?
            """,
            (client_id,),
        ).fetchone()

        if existing is None:
            return False, "Client introuvable."

        connection.execute(
            """
            UPDATE clients
            SET
                first_name = ?,
                last_name = ?,
                email = ?,
                phone = ?,
                address = ?,
                notes = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                first_name,
                last_name,
                email,
                phone,
                address,
                notes,
                client_id,
            ),
        )

        add_history(
            connection,
            client_id,
            "Modification",
            "Informations du client modifiées.",
        )

    return True, "Client modifié."


def delete_client(client_id):
    """Supprime définitivement un client."""

    with get_connection() as connection:
        existing = connection.execute(
            """
            SELECT id
            FROM clients
            WHERE id = ?
            """,
            (client_id,),
        ).fetchone()

        if existing is None:
            return False, "Client introuvable."

        connection.execute(
            """
            DELETE FROM clients
            WHERE id = ?
            """,
            (client_id,),
        )

    return True, "Client supprimé."


def get_client_history(client_id):
    """Retourne l'historique d'un client."""

    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM client_history
            WHERE client_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (client_id,),
        ).fetchall()


def count_clients():
    """Retourne le nombre total de clients."""

    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM clients
            """
        ).fetchone()

    return row["total"]


def get_clients_for_csv():
    """Retourne les clients triés pour l'export CSV."""

    with get_connection() as connection:
        return connection.execute(
            """
            SELECT
                first_name,
                last_name,
                email,
                phone,
                address,
                notes,
                created_at
            FROM clients
            ORDER BY last_name ASC, first_name ASC
            """
        ).fetchall()