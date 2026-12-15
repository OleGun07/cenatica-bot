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
                    """
                )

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
