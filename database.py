"""SQLite storage. On Render Free the local filesystem is ephemeral."""
import sqlite3
from contextlib import closing
from pathlib import Path


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        with closing(self.connect()) as connection:
            with connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        telegram_id INTEGER PRIMARY KEY,
                        address TEXT,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE IF NOT EXISTS favorites (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        telegram_id INTEGER NOT NULL,
                        product_key TEXT NOT NULL,
                        product_name TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(telegram_id, product_key),
                        FOREIGN KEY(telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
                    );
                    CREATE TABLE IF NOT EXISTS price_tracking (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        telegram_id INTEGER NOT NULL,
                        product_query TEXT NOT NULL,
                        target_price REAL,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY(telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
                    );
                    CREATE TABLE IF NOT EXISTS basket_items (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        telegram_id INTEGER NOT NULL,
                        product_key TEXT NOT NULL,
                        quantity TEXT NOT NULL DEFAULT '1',
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(telegram_id, product_key),
                        FOREIGN KEY(telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
                    );
                    CREATE TABLE IF NOT EXISTS product_identity_map (
                        provider TEXT NOT NULL,
                        external_id TEXT NOT NULL,
                        canonical_id TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(provider, external_id)
                    );
                    """
                )
                favorite_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(favorites)")
                }
                if "product_name" not in favorite_columns:
                    connection.execute(
                        "ALTER TABLE favorites ADD COLUMN product_name TEXT NOT NULL DEFAULT ''"
                    )

    def register_product_identity(
        self, provider: str, external_id: str, canonical_id: str
    ) -> None:
        """Persist an explicit SKU mapping; reject attempts to remap an existing SKU."""
        provider = provider.strip()
        external_id = external_id.strip()
        canonical_id = canonical_id.strip()
        if not provider or not external_id or not canonical_id:
            raise ValueError("provider, external_id and canonical_id must not be empty")
        with closing(self.connect()) as connection:
            with connection:
                row = connection.execute(
                    """
                    SELECT canonical_id FROM product_identity_map
                    WHERE provider = ? AND external_id = ?
                    """,
                    (provider, external_id),
                ).fetchone()
                if row:
                    if row["canonical_id"] != canonical_id:
                        raise ValueError(
                            f"mapping already exists for {provider}:{external_id}"
                        )
                    return
                connection.execute(
                    """
                    INSERT INTO product_identity_map
                    (provider, external_id, canonical_id)
                    VALUES (?, ?, ?)
                    """,
                    (provider, external_id, canonical_id),
                )

    def resolve_product_identity(self, provider: str, external_id: str) -> str | None:
        """Resolve only an exact provider + external SKU pair."""
        provider = provider.strip()
        external_id = external_id.strip()
        if not provider or not external_id:
            return None
        with closing(self.connect()) as connection:
            row = connection.execute(
                """
                SELECT canonical_id FROM product_identity_map
                WHERE provider = ? AND external_id = ?
                """,
                (provider, external_id),
            ).fetchone()
        return row["canonical_id"] if row else None

    def get_address(self, telegram_id: int):
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT address FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
        return row["address"] if row else None

    def save_address(self, telegram_id: int, address: str) -> None:
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO users (telegram_id, address)
                    VALUES (?, ?)
                    ON CONFLICT(telegram_id) DO UPDATE SET
                        address = excluded.address,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (telegram_id, address),
                )

    def add_basket_item(self, telegram_id: int, product_key: str, quantity: str = "1") -> None:
        self._ensure_user(telegram_id)
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO basket_items (telegram_id, product_key, quantity)
                    VALUES (?, ?, ?)
                    ON CONFLICT(telegram_id, product_key) DO UPDATE SET
                        quantity = excluded.quantity,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (telegram_id, product_key, quantity),
                )

    def update_basket_quantity(self, telegram_id: int, product_key: str, quantity: str) -> bool:
        """Replace quantity for an existing basket line; return whether it existed."""
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    UPDATE basket_items
                    SET quantity = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE telegram_id = ? AND product_key = ?
                    """,
                    (quantity, telegram_id, product_key),
                )
        return cursor.rowcount > 0

    def get_basket(self, telegram_id: int) -> list[dict]:
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT product_key, quantity FROM basket_items
                WHERE telegram_id = ? ORDER BY id
                """,
                (telegram_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_basket_item(self, telegram_id: int, product_key: str) -> bool:
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    "DELETE FROM basket_items WHERE telegram_id = ? AND product_key = ?",
                    (telegram_id, product_key),
                )
        return cursor.rowcount > 0

    def clear_basket(self, telegram_id: int) -> None:
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    "DELETE FROM basket_items WHERE telegram_id = ?",
                    (telegram_id,),
                )

    def add_favorite(
        self, telegram_id: int, product_key: str, product_name: str = ""
    ) -> bool:
        """Save a product once and retain its display name."""
        product_key = product_key.strip()
        product_name = product_name.strip()
        if not product_key:
            raise ValueError("product_key must not be empty")
        self._ensure_user(telegram_id)
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO favorites
                    (telegram_id, product_key, product_name)
                    VALUES (?, ?, ?)
                    """,
                    (telegram_id, product_key, product_name),
                )
                inserted = cursor.rowcount > 0
                if not inserted and product_name:
                    connection.execute(
                        """
                        UPDATE favorites SET product_name = ?
                        WHERE telegram_id = ? AND product_key = ?
                        """,
                        (product_name, telegram_id, product_key),
                    )
        return inserted

    def get_favorites(self, telegram_id: int) -> list[dict]:
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT product_key, product_name FROM favorites
                WHERE telegram_id = ? ORDER BY id
                """,
                (telegram_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_favorite(self, telegram_id: int, product_key: str) -> bool:
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    "DELETE FROM favorites WHERE telegram_id = ? AND product_key = ?",
                    (telegram_id, product_key),
                )
        return cursor.rowcount > 0

    def _ensure_user(self, telegram_id: int) -> None:
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    "INSERT OR IGNORE INTO users (telegram_id) VALUES (?)",
                    (telegram_id,),
                )
