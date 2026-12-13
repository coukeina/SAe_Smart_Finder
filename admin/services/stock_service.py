from database import get_connection


def init_stock_tables():
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                reference TEXT NOT NULL UNIQUE,
                quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity >= 0),
                price REAL NOT NULL DEFAULT 0 CHECK(price >= 0),
                category TEXT,
                alert_threshold INTEGER NOT NULL DEFAULT 0 CHECK(alert_threshold >= 0),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                movement_type TEXT NOT NULL CHECK(
                    movement_type IN ('entry', 'exit')
                ),
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                note TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY(product_id)
                    REFERENCES products(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_products_reference
            ON products(reference);

            CREATE INDEX IF NOT EXISTS idx_products_category
            ON products(category);

            CREATE INDEX IF NOT EXISTS idx_stock_movements_product
            ON stock_movements(product_id);
            """
        )


def get_products(search="", category=""):
    search = (search or "").strip()
    category = (category or "").strip()

    query = """
        SELECT *
        FROM products
        WHERE 1 = 1
    """

    params = []

    if search:
        value = f"%{search}%"

        query += """
            AND (
                name LIKE ?
                OR reference LIKE ?
                OR category LIKE ?
            )
        """

        params.extend([
            value,
            value,
            value,
        ])

    if category:
        query += " AND category = ?"
        params.append(category)

    query += """
        ORDER BY
            CASE
                WHEN quantity <= alert_threshold THEN 0
                ELSE 1
            END,
            name ASC
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            params,
        ).fetchall()


def get_product(product_id):
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()


def get_categories():
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT DISTINCT category
            FROM products
            WHERE category IS NOT NULL
              AND TRIM(category) != ''
            ORDER BY category ASC
            """
        ).fetchall()

    return [
        row["category"]
        for row in rows
    ]


def create_product(
    name,
    reference,
    quantity,
    price,
    category,
    alert_threshold,
):
    name = (name or "").strip()
    reference = (reference or "").strip().upper()
    category = (category or "").strip()

    if not name:
        return False, "Le nom du produit est obligatoire."

    if not reference:
        return False, "La référence du produit est obligatoire."

    try:
        quantity = int(quantity)
        price = float(price)
        alert_threshold = int(alert_threshold)

    except (TypeError, ValueError):
        return False, "Quantité, prix ou seuil invalide."

    if quantity < 0:
        return False, "La quantité ne peut pas être négative."

    if price < 0:
        return False, "Le prix ne peut pas être négatif."

    if alert_threshold < 0:
        return False, "Le seuil d'alerte ne peut pas être négatif."

    with get_connection() as connection:
        duplicate = connection.execute(
            """
            SELECT id
            FROM products
            WHERE reference = ?
            """,
            (reference,),
        ).fetchone()

        if duplicate:
            return False, "Cette référence produit existe déjà."

        cursor = connection.execute(
            """
            INSERT INTO products (
                name,
                reference,
                quantity,
                price,
                category,
                alert_threshold
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                reference,
                quantity,
                price,
                category,
                alert_threshold,
            ),
        )

        product_id = cursor.lastrowid

        if quantity > 0:
            connection.execute(
                """
                INSERT INTO stock_movements (
                    product_id,
                    movement_type,
                    quantity,
                    note
                )
                VALUES (?, 'entry', ?, ?)
                """,
                (
                    product_id,
                    quantity,
                    "Stock initial",
                ),
            )

    return True, product_id


def update_product(
    product_id,
    name,
    reference,
    price,
    category,
    alert_threshold,
):
    name = (name or "").strip()
    reference = (reference or "").strip().upper()
    category = (category or "").strip()

    if not name:
        return False, "Le nom du produit est obligatoire."

    if not reference:
        return False, "La référence du produit est obligatoire."

    try:
        price = float(price)
        alert_threshold = int(alert_threshold)

    except (TypeError, ValueError):
        return False, "Prix ou seuil invalide."

    if price < 0:
        return False, "Le prix ne peut pas être négatif."

    if alert_threshold < 0:
        return False, "Le seuil d'alerte ne peut pas être négatif."

    with get_connection() as connection:
        product = connection.execute(
            """
            SELECT id
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()

        if product is None:
            return False, "Produit introuvable."

        duplicate = connection.execute(
            """
            SELECT id
            FROM products
            WHERE reference = ?
              AND id != ?
            """,
            (
                reference,
                product_id,
            ),
        ).fetchone()

        if duplicate:
            return False, "Cette référence est déjà utilisée."

        connection.execute(
            """
            UPDATE products
            SET
                name = ?,
                reference = ?,
                price = ?,
                category = ?,
                alert_threshold = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                name,
                reference,
                price,
                category,
                alert_threshold,
                product_id,
            ),
        )

    return True, "Produit modifié."


def delete_product(product_id):
    with get_connection() as connection:
        product = connection.execute(
            """
            SELECT id
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()

        if product is None:
            return False, "Produit introuvable."

        connection.execute(
            """
            DELETE FROM products
            WHERE id = ?
            """,
            (product_id,),
        )

    return True, "Produit supprimé."


def add_stock_movement(
    product_id,
    movement_type,
    quantity,
    note="",
):
    movement_type = (movement_type or "").strip().lower()
    note = (note or "").strip()

    if movement_type not in {"entry", "exit"}:
        return False, "Type de mouvement invalide."

    try:
        quantity = int(quantity)

    except (TypeError, ValueError):
        return False, "Quantité invalide."

    if quantity <= 0:
        return False, "La quantité doit être supérieure à zéro."

    with get_connection() as connection:
        product = connection.execute(
            """
            SELECT *
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()

        if product is None:
            return False, "Produit introuvable."

        current_quantity = product["quantity"]

        if movement_type == "entry":
            new_quantity = current_quantity + quantity

        else:
            if quantity > current_quantity:
                return False, "Stock insuffisant pour effectuer cette sortie."

            new_quantity = current_quantity - quantity

        connection.execute(
            """
            UPDATE products
            SET
                quantity = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                new_quantity,
                product_id,
            ),
        )

        connection.execute(
            """
            INSERT INTO stock_movements (
                product_id,
                movement_type,
                quantity,
                note
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                product_id,
                movement_type,
                quantity,
                note,
            ),
        )

    return True, "Mouvement de stock enregistré."


def get_movements(limit=None):
    query = """
        SELECT
            stock_movements.id,
            stock_movements.product_id,
            stock_movements.movement_type,
            stock_movements.quantity,
            stock_movements.note,
            stock_movements.created_at,

            products.name AS product_name,
            products.reference AS product_reference

        FROM stock_movements

        JOIN products
            ON products.id = stock_movements.product_id

        ORDER BY
            stock_movements.created_at DESC,
            stock_movements.id DESC
    """

    params = []

    if limit is not None:
        query += " LIMIT ?"
        params.append(int(limit))

    with get_connection() as connection:
        return connection.execute(
            query,
            params,
        ).fetchall()


def count_products():
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM products
            """
        ).fetchone()

    return row["total"]


def count_low_stock_products():
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM products
            WHERE quantity <= alert_threshold
            """
        ).fetchone()

    return row["total"]


def get_stock_value():
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT COALESCE(
                SUM(quantity * price),
                0
            ) AS total
            FROM products
            """
        ).fetchone()

    return float(row["total"])