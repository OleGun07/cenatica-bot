"""SQLite storage. On Render Free the local filesystem is ephemeral."""
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

from providers.base import Product
from contextlib import closing
from pathlib import Path

def _public_freshness(observed_at: str) -> str:
    """Classify public observations without presenting old snapshots as live prices."""
    try:
        timestamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            return "unknown"
        age_seconds = (datetime.now(timezone.utc) - timestamp.astimezone(timezone.utc)).total_seconds()
    except (TypeError, ValueError):
        return "unknown"
    if age_seconds < -300:
        return "future"
    if age_seconds <= 24 * 60 * 60:
        return "fresh"
    if age_seconds <= 7 * 24 * 60 * 60:
        return "outdated"
    return "archive"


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
                        target_price_decimal TEXT,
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
                    CREATE TABLE IF NOT EXISTS price_observations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        provider TEXT NOT NULL,
                        external_id TEXT NOT NULL,
                        address TEXT NOT NULL,
                        price TEXT NOT NULL,
                        old_price TEXT,
                        currency TEXT NOT NULL,
                        availability TEXT NOT NULL,
                        discount_kind TEXT NOT NULL,
                        discount_eligibility TEXT,
                        observed_at TEXT NOT NULL,
                        UNIQUE(provider, external_id, address, observed_at)
                    );
                    CREATE INDEX IF NOT EXISTS idx_price_observations_lookup
                    ON price_observations(provider, external_id, address, observed_at);
                    CREATE TABLE IF NOT EXISTS price_alert_deliveries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        tracking_id INTEGER NOT NULL,
                        observation_id INTEGER NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending'
                            CHECK(status IN ('pending', 'sent')),
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        sent_at TEXT,
                        UNIQUE(tracking_id, observation_id),
                        FOREIGN KEY(tracking_id) REFERENCES price_tracking(id) ON DELETE CASCADE,
                        FOREIGN KEY(observation_id) REFERENCES price_observations(id) ON DELETE CASCADE
                    );
                    CREATE INDEX IF NOT EXISTS idx_price_alert_deliveries_pending
                    ON price_alert_deliveries(status, id);
                    CREATE TABLE IF NOT EXISTS product_identity_map (
                        provider TEXT NOT NULL,
                        external_id TEXT NOT NULL,
                        canonical_id TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(provider, external_id)
                    );
                    CREATE TABLE IF NOT EXISTS catalog_products (
                        provider TEXT NOT NULL,
                        external_id TEXT NOT NULL,
                        name TEXT NOT NULL,
                        brand TEXT,
                        quantity TEXT,
                        category_id TEXT,
                        category_name TEXT,
                        product_url TEXT,
                        currency TEXT NOT NULL DEFAULT 'RUB',
                        first_seen_at TEXT NOT NULL,
                        last_seen_at TEXT NOT NULL,
                        PRIMARY KEY(provider, external_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_catalog_products_name
                    ON catalog_products(name);
                    CREATE TABLE IF NOT EXISTS public_catalog_observations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        provider TEXT NOT NULL,
                        external_id TEXT NOT NULL,
                        name TEXT NOT NULL,
                        price TEXT NOT NULL,
                        old_price TEXT,
                        quantity TEXT,
                        availability TEXT,
                        discount_text TEXT,
                        brand TEXT,
                        category_id TEXT,
                        category_name TEXT,
                        source_url TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        address_scope TEXT NOT NULL DEFAULT 'unscoped',
                        UNIQUE(provider, external_id, source_url, observed_at)
                    );
                    CREATE INDEX IF NOT EXISTS idx_public_catalog_name
                    ON public_catalog_observations(name, observed_at);
                    CREATE TABLE IF NOT EXISTS catalog_sync_runs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        provider TEXT NOT NULL,
                        address TEXT NOT NULL,
                        started_at TEXT NOT NULL,
                        finished_at TEXT,
                        source_name TEXT NOT NULL DEFAULT '',
                        pages_read INTEGER NOT NULL DEFAULT 0,
                        products_seen INTEGER NOT NULL DEFAULT 0,
                        unique_products INTEGER NOT NULL DEFAULT 0,
                        complete INTEGER NOT NULL DEFAULT 0,
                        stopped_reason TEXT NOT NULL DEFAULT 'running'
                    );
                    CREATE INDEX IF NOT EXISTS idx_catalog_sync_address
                    ON catalog_sync_runs(provider, address, started_at);
                    """
                )
                sync_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(catalog_sync_runs)")
                }
                if "source_name" not in sync_columns:
                    connection.execute(
                        "ALTER TABLE catalog_sync_runs "
                        "ADD COLUMN source_name TEXT NOT NULL DEFAULT ''"
                    )
                price_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(price_observations)")
                }
                if "discount_eligibility" not in price_columns:
                    connection.execute(
                        "ALTER TABLE price_observations ADD COLUMN discount_eligibility TEXT"
                    )
                favorite_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(favorites)")
                }
                if "product_name" not in favorite_columns:
                    connection.execute("ALTER TABLE favorites ADD COLUMN product_name TEXT NOT NULL DEFAULT ''")
                user_columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
                for column in ("address_latitude", "address_longitude"):
                    if column not in user_columns:
                        connection.execute(f"ALTER TABLE users ADD COLUMN {column} REAL")
                catalog_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(catalog_products)")
                }
                for column, definition in (
                    ("brand", "TEXT"),
                    ("category_id", "TEXT"),
                    ("category_name", "TEXT"),
                ):
                    if column not in catalog_columns:
                        connection.execute(
                            f"ALTER TABLE catalog_products ADD COLUMN {column} {definition}"
                        )
                public_columns = {row["name"] for row in connection.execute("PRAGMA table_info(public_catalog_observations)")}
                for column in ("brand", "category_id", "category_name"):
                    if column not in public_columns:
                        connection.execute(f"ALTER TABLE public_catalog_observations ADD COLUMN {column} TEXT")
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS idx_catalog_products_category
                    ON catalog_products(provider, category_id)
                """)
                tracking_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(price_tracking)")
                }
                for column, definition in (
                    ("provider", "TEXT"),
                    ("external_id", "TEXT"),
                    ("address", "TEXT"),
                    ("target_price_decimal", "TEXT"),
                ):
                    if column not in tracking_columns:
                        connection.execute(
                            f"ALTER TABLE price_tracking ADD COLUMN {column} {definition}"
                        )

    def upsert_catalog_product(
        self, provider: str, external_id: str, name: str, *,
        brand: str | None = None, quantity: str | None = None,
        category_id: str | None = None, category_name: str | None = None,
        product_url: str | None = None, currency: str = "RUB",
        observed_at: str | None = None,
    ) -> None:
        """Insert or refresh one retailer SKU without overwriting first_seen_at."""
        values = [provider, external_id, name]
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("provider, external_id and name must not be empty")
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("currency must be a three-letter code")
        timestamp = observed_at or __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat()
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO catalog_products
                    (provider, external_id, name, brand, quantity, category_id,
                     category_name, product_url, currency, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider, external_id) DO UPDATE SET
                        name=excluded.name, brand=excluded.brand,
                        quantity=excluded.quantity, category_id=excluded.category_id,
                        category_name=excluded.category_name, product_url=excluded.product_url,
                        currency=excluded.currency, last_seen_at=excluded.last_seen_at
                    """,
                    (provider.strip(), external_id.strip(), name.strip(), brand, quantity,
                     category_id, category_name, product_url, currency.upper(),
                     timestamp, timestamp),
                )

    def save_catalog_offer(self, product: Product) -> bool:
        """Atomically save a catalog card and its address-scoped price snapshot."""
        if not product.address or not product.address.strip():
            raise ValueError("address is required for a catalog offer")
        timestamp = product.observed_at.astimezone(timezone.utc).isoformat()
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO catalog_products
                    (provider, external_id, name, brand, quantity, category_id,
                     category_name, product_url, currency, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider, external_id) DO UPDATE SET
                        name=excluded.name, brand=excluded.brand,
                        quantity=excluded.quantity, category_id=excluded.category_id,
                        category_name=excluded.category_name,
                        product_url=excluded.product_url, currency=excluded.currency,
                        last_seen_at=excluded.last_seen_at
                    """,
                    (product.provider, product.external_id, product.name,
                     product.brand, product.quantity, product.category_id,
                     product.category_name, product.product_url, product.currency,
                     timestamp, timestamp),
                )
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO price_observations
                    (provider, external_id, address, price, old_price, currency,
                     availability, discount_kind, discount_eligibility, observed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product.provider, product.external_id, product.address.strip(),
                        str(product.price),
                        str(product.old_price) if product.old_price is not None else None,
                        product.currency, product.availability.value,
                        product.discount_kind.value, product.discount_eligibility, timestamp,
                    ),
                )
        return cursor.rowcount > 0

    def search_catalog_products(
        self, query: str = "", *, provider: str | None = None,
        category_id: str | None = None, limit: int = 100, offset: int = 0,
    ) -> list[dict]:
        """Search the product master catalog; offer prices remain address-scoped."""
        if limit < 1 or limit > 500 or offset < 0:
            raise ValueError("invalid pagination")
        clauses, params = [], []
        if query.strip():
            clauses.append("name LIKE ?")
            params.append("%" + query.strip() + "%")
        if provider:
            clauses.append("provider = ?")
            params.append(provider.strip())
        if category_id:
            clauses.append("category_id = ?")
            params.append(category_id.strip())
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM catalog_products" + where +
                " ORDER BY name COLLATE NOCASE LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        return [dict(row) for row in rows]

    def start_catalog_sync(
        self, provider: str, address: str, started_at: str, source_name: str = ""
    ) -> int:
        if not provider.strip() or not address.strip() or not started_at.strip():
            raise ValueError("provider, address and started_at are required")
        if not isinstance(source_name, str):
            raise ValueError("source_name must be a string")
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """INSERT INTO catalog_sync_runs
                    (provider, address, started_at, source_name)
                    VALUES (?, ?, ?, ?)""",
                    (provider.strip(), address.strip(), started_at, source_name.strip()),
                )
                return int(cursor.lastrowid)

    def finish_catalog_sync(
        self, run_id: int, *, finished_at: str, pages_read: int,
        products_seen: int, unique_products: int, complete: bool,
        stopped_reason: str,
    ) -> None:
        if min(pages_read, products_seen, unique_products) < 0:
            raise ValueError("sync counters cannot be negative")
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """UPDATE catalog_sync_runs SET finished_at=?, pages_read=?,
                    products_seen=?, unique_products=?, complete=?, stopped_reason=?
                    WHERE id=?""",
                    (finished_at, pages_read, products_seen, unique_products,
                     int(complete), stopped_reason, run_id),
                )
                if cursor.rowcount == 0:
                    raise ValueError("unknown catalog sync run")

    def get_latest_catalog_sync(self, provider: str, address: str) -> dict | None:
        with closing(self.connect()) as connection:
            row = connection.execute(
                """SELECT * FROM catalog_sync_runs WHERE provider=? AND address=?
                ORDER BY id DESC LIMIT 1""",
                (provider.strip(), address.strip()),
            ).fetchone()
        return dict(row) if row else None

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

    def record_price_observation(self, product: Product) -> bool:
        """Store one verified offer snapshot; return False for an exact duplicate."""
        if not product.address or not product.address.strip():
            raise ValueError("address is required for a price observation")
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO price_observations
                    (provider, external_id, address, price, old_price, currency,
                     availability, discount_kind, discount_eligibility, observed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product.provider, product.external_id, product.address.strip(),
                        str(product.price),
                        str(product.old_price) if product.old_price is not None else None,
                        product.currency, product.availability.value,
                        product.discount_kind.value, product.discount_eligibility,
                        product.observed_at.astimezone(timezone.utc).isoformat(),
                    ),
                )
        return cursor.rowcount > 0

    def get_price_observation_id(self, product: Product) -> int | None:
        """Find the stored snapshot matching an offer's exact observation timestamp."""
        with closing(self.connect()) as connection:
            row = connection.execute(
                """
                SELECT id FROM price_observations
                WHERE provider = ? AND external_id = ? AND address = ?
                  AND observed_at = ?
                """,
                (
                    product.provider, product.external_id, product.address.strip(),
                    product.observed_at.astimezone(timezone.utc).isoformat(),
                ),
            ).fetchone()
        return int(row["id"]) if row else None

    def search_address_offers(
        self, address: str, *, query: str = "", provider: str | None = None,
        category_id: str | None = None, limit: int = 100, offset: int = 0,
    ) -> list[dict]:
        """Return the newest stored offer per SKU for one exact address."""
        address = address.strip()
        if not address:
            raise ValueError("address is required")
        if limit < 1 or limit > 500 or offset < 0:
            raise ValueError("invalid pagination")
        clauses = ["o.address = ?"]
        params: list = [address]
        if query.strip():
            clauses.append("p.name LIKE ?")
            params.append("%" + query.strip() + "%")
        if provider:
            clauses.append("p.provider = ?")
            params.append(provider.strip())
        if category_id:
            clauses.append("p.category_id = ?")
            params.append(category_id.strip())
        where = " AND ".join(clauses)
        sql = f"""
            SELECT p.provider, p.external_id, p.name, p.brand, p.quantity,
                   p.category_id, p.category_name, p.product_url,
                   p.currency, o.address, o.price, o.old_price, o.availability,
                   o.discount_kind, o.discount_eligibility, o.observed_at
            FROM catalog_products AS p
            JOIN price_observations AS o
              ON o.provider = p.provider AND o.external_id = p.external_id
            JOIN (
                SELECT provider, external_id, address, MAX(observed_at) AS latest
                FROM price_observations
                WHERE address = ?
                GROUP BY provider, external_id, address
            ) AS latest
              ON latest.provider = o.provider
             AND latest.external_id = o.external_id
             AND latest.address = o.address
             AND latest.latest = o.observed_at
            WHERE {where}
            ORDER BY p.name COLLATE NOCASE
            LIMIT ? OFFSET ?
        """
        with closing(self.connect()) as connection:
            rows = connection.execute(
                sql, (address, *params, limit, offset)
            ).fetchall()
        return [
            {
                **dict(row),
                "price": Decimal(row["price"]),
                "old_price": Decimal(row["old_price"])
                if row["old_price"] is not None else None,
            }
            for row in rows
        ]

    def list_address_categories(
        self, address: str, *, provider: str | None = None
    ) -> list[dict]:
        """List categories that have at least one stored offer for this address."""
        address = address.strip()
        if not address:
            raise ValueError("address is required")
        clauses = [
            "o.address = ?",
            "o.availability = 'in_stock'",
            "datetime(o.observed_at) >= datetime('now', '-24 hours')",
            "datetime(o.observed_at) <= datetime('now')",
            "p.category_id IS NOT NULL",
            "p.category_name IS NOT NULL",
        ]
        params: list = [address]
        if provider:
            clauses.append("p.provider = ?")
            params.append(provider.strip())
        where = " AND ".join(clauses)
        with closing(self.connect()) as connection:
            rows = connection.execute(
                f"""
                SELECT p.category_id, p.category_name, COUNT(DISTINCT p.external_id) AS product_count
                FROM catalog_products AS p
                JOIN price_observations AS o
                  ON o.provider = p.provider AND o.external_id = p.external_id
                JOIN (
                    SELECT provider, external_id, address, MAX(observed_at) AS latest
                    FROM price_observations
                    WHERE address = ?
                    GROUP BY provider, external_id, address
                ) AS latest
                  ON latest.provider = o.provider
                 AND latest.external_id = o.external_id
                 AND latest.address = o.address
                 AND latest.latest = o.observed_at
                WHERE {where}
                GROUP BY p.category_id, p.category_name
                ORDER BY p.category_name COLLATE NOCASE
                """,
                (address, *params),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_price_history(
        self, provider: str, external_id: str, address: str, *, limit: int = 100
    ) -> list[dict]:
        """Return newest snapshots first for an exact offer and address."""
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT id, price, old_price, currency, availability, discount_kind,
                       observed_at
                FROM price_observations
                WHERE provider = ? AND external_id = ? AND address = ?
                ORDER BY observed_at DESC, id DESC
                LIMIT ?
                """,
                (provider.strip(), external_id.strip(), address.strip(), limit),
            ).fetchall()
        return [
            {
                **dict(row),
                "price": Decimal(row["price"]),
                "old_price": Decimal(row["old_price"]) if row["old_price"] is not None else None,
            }
            for row in rows
        ]

    def get_address(self, telegram_id: int):
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT address FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
        return row["address"] if row else None

    def save_address(self, telegram_id: int, address: str, latitude: float | None = None, longitude: float | None = None) -> None:
        address = address.strip()
        if not address or ((latitude is None) != (longitude is None)):
            raise ValueError("invalid address or coordinates")
        if latitude is not None and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("invalid coordinates")
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """INSERT INTO users (telegram_id, address, address_latitude, address_longitude)
                    VALUES (?, ?, ?, ?) ON CONFLICT(telegram_id) DO UPDATE SET
                    address=excluded.address, address_latitude=excluded.address_latitude,
                    address_longitude=excluded.address_longitude, updated_at=CURRENT_TIMESTAMP""",
                    (telegram_id, address, latitude, longitude),
                )

    def get_address_coordinates(self, telegram_id: int) -> tuple[float, float] | None:
        with closing(self.connect()) as connection:
            row = connection.execute("SELECT address_latitude, address_longitude FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
        if not row or row["address_latitude"] is None or row["address_longitude"] is None:
            return None
        return float(row["address_latitude"]), float(row["address_longitude"])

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

    def add_price_tracking(
        self, telegram_id: int, product_query: str, target_price: Decimal | None
    ) -> int:
        """Create an active target-price rule and return its ID."""
        product_query = product_query.strip()
        if not product_query:
            raise ValueError("product_query must not be empty")
        if target_price is not None and (
            not target_price.is_finite() or target_price <= 0
        ):
            raise ValueError("target_price must be a positive finite amount")
        self._ensure_user(telegram_id)
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO price_tracking
                    (telegram_id, product_query, target_price, target_price_decimal)
                    VALUES (?, ?, ?, ?)
                    """,
                    (telegram_id, product_query, float(target_price) if target_price is not None else None,
                     str(target_price) if target_price is not None else None),
                )
                return int(cursor.lastrowid)

    def save_public_catalog_products(self, products: list) -> int:
        """Store public-index snapshots separately from address-scoped offers."""
        saved = 0
        with closing(self.connect()) as connection:
            with connection:
                for product in products:
                    if getattr(product, "address_scoped", True):
                        raise ValueError("Public index products must remain unscoped")
                    cursor = connection.execute(
                        """
                        INSERT OR IGNORE INTO public_catalog_observations
                        (provider, external_id, name, price, old_price, quantity,
                         availability, discount_text, brand, category_id, category_name,
                         source_url, observed_at, address_scope)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unscoped')
                        """,
                        (
                            product.provider, product.external_id, product.name,
                            str(product.price),
                            str(product.old_price) if product.old_price is not None else None,
                            product.quantity, product.availability, product.discount_text,
                            getattr(product, 'brand', None), getattr(product, 'category_id', None),
                            getattr(product, 'category_name', None), product.source_url,
                            product.observed_at.isoformat(),
                        ),
                    )
                    saved += max(cursor.rowcount, 0)
        return saved

    def search_public_catalog(
        self, query: str = "", *, provider: str | None = None, limit: int = 20
    ) -> list[dict]:
        """Search latest public observations using Unicode-aware Python matching."""
        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100")
        params: list = []
        provider_clause = ""
        if provider:
            provider_clause = " AND p.provider = ?"
            params.append(provider.strip())
        sql = f"""
            SELECT p.provider, p.external_id, p.name, p.price, p.old_price,
                   p.quantity, p.availability, p.discount_text, p.brand, p.category_id,
                   p.category_name, p.source_url, p.observed_at, p.address_scope
            FROM public_catalog_observations AS p
            JOIN (
                SELECT provider, external_id, MAX(observed_at) AS latest_at
                FROM public_catalog_observations
                GROUP BY provider, external_id
            ) AS latest
              ON latest.provider = p.provider
             AND latest.external_id = p.external_id
             AND latest.latest_at = p.observed_at
            WHERE p.address_scope = 'unscoped'{provider_clause}
            ORDER BY p.name COLLATE NOCASE
        """
        with closing(self.connect()) as connection:
            rows = connection.execute(sql, params).fetchall()
        needle = query.strip().casefold()
        results = []
        for row in rows:
            if needle and needle not in row["name"].casefold():
                continue
            results.append({
                **dict(row),
                "price": Decimal(row["price"]),
                "old_price": Decimal(row["old_price"]) if row["old_price"] else None,
                "freshness": _public_freshness(row["observed_at"]),
            })
            if len(results) >= limit:
                break
        return results

    def list_public_discounts(
        self, *, provider: str | None = None, limit: int = 20
    ) -> list[dict]:
        """Return latest public observations with a strictly lower current price."""
        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100")
        params: list = []
        provider_clause = ""
        if provider:
            provider_clause = " AND p.provider = ?"
            params.append(provider.strip())
        sql = f"""
            SELECT p.provider, p.external_id, p.name, p.price, p.old_price,
                   p.quantity, p.availability, p.discount_text, p.source_url,
                   p.observed_at, p.address_scope
            FROM public_catalog_observations AS p
            WHERE p.address_scope = 'unscoped'{provider_clause}
              AND p.old_price IS NOT NULL
              AND CAST(p.old_price AS REAL) > CAST(p.price AS REAL)
              AND NOT EXISTS (
                  SELECT 1 FROM public_catalog_observations AS newer
                  WHERE newer.provider = p.provider
                    AND newer.external_id = p.external_id
                    AND newer.observed_at > p.observed_at
              )
            ORDER BY
              (CAST(p.old_price AS REAL) - CAST(p.price AS REAL)) DESC,
              p.name COLLATE NOCASE
            LIMIT ?
        """
        params.append(limit)
        with closing(self.connect()) as connection:
            rows = connection.execute(sql, params).fetchall()
        return [
            {
                **dict(row),
                "price": Decimal(row["price"]),
                "old_price": Decimal(row["old_price"]),
                "freshness": _public_freshness(row["observed_at"]),
            }
            for row in rows
        ]

    def get_price_tracking(self, telegram_id: int, *, active_only: bool = True) -> list[dict]:
        """List a user's price rules, newest first."""
        query = """
            SELECT id, product_query, target_price, target_price_decimal, is_active, created_at
            FROM price_tracking WHERE telegram_id = ?
        """
        if active_only:
            query += " AND is_active = 1"
        query += " ORDER BY id DESC"
        with closing(self.connect()) as connection:
            rows = connection.execute(query, (telegram_id,)).fetchall()
        return [
            {
                **dict(row),
                "target_price": Decimal(row["target_price_decimal"]) if row["target_price_decimal"] is not None else Decimal(str(row["target_price"])) if row["target_price"] is not None else None,
                "is_active": bool(row["is_active"]),
            }
            for row in rows
        ]

    def add_verified_price_tracking(
        self, telegram_id: int, product_query: str, provider: str,
        external_id: str, address: str, target_price: Decimal
    ) -> int:
        """Create a target rule bound to an exact provider SKU and delivery address."""
        values = [product_query.strip(), provider.strip(), external_id.strip(), address.strip()]
        if not all(values):
            raise ValueError("product, provider, external_id and address are required")
        if not target_price.is_finite() or target_price <= 0:
            raise ValueError("target_price must be a positive finite amount")
        self._ensure_user(telegram_id)
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO price_tracking
                    (telegram_id, product_query, target_price, target_price_decimal, provider, external_id, address)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (telegram_id, values[0], float(target_price), str(target_price), values[1], values[2], values[3]),
                )
                return int(cursor.lastrowid)

    def get_verified_price_tracking(self, telegram_id: int) -> list[dict]:
        """Return active rules with an exact product and address binding."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT id, product_query, target_price, target_price_decimal, provider, external_id, address
                FROM price_tracking
                WHERE telegram_id = ? AND is_active = 1
                  AND provider IS NOT NULL AND external_id IS NOT NULL AND address IS NOT NULL
                ORDER BY id DESC
                """,
                (telegram_id,),
            ).fetchall()
        return [
            {**dict(row), "target_price": Decimal(row["target_price_decimal"]) if row["target_price_decimal"] is not None else Decimal(str(row["target_price"]))}
            for row in rows
        ]

    def get_verified_price_tracking_for_offer(
        self, provider: str, external_id: str, address: str
    ) -> list[dict]:
        """Return active exact-SKU/address rules with their owning Telegram IDs."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT id, telegram_id, product_query, target_price, target_price_decimal,
                       provider, external_id, address
                FROM price_tracking
                WHERE is_active = 1 AND provider = ? AND external_id = ?
                  AND address = ?
                ORDER BY id
                """,
                (provider.strip(), external_id.strip(), address.strip()),
            ).fetchall()
        return [
            {
                **dict(row),
                "target_price": (
                    Decimal(row["target_price_decimal"])
                    if row["target_price_decimal"] is not None
                    else Decimal(str(row["target_price"]))
                ),
            }
            for row in rows
        ]

    def queue_price_alert(self, telegram_id: int, tracking_id: int, observation_id: int) -> int | None:
        """Queue only an owned, exact-match, in-stock observation at/below target."""
        with closing(self.connect()) as connection:
            with connection:
                row = connection.execute(
                    """
                    SELECT r.target_price, r.target_price_decimal, o.price, o.availability
                    FROM price_tracking AS r
                    JOIN price_observations AS o
                      ON o.provider = r.provider AND o.external_id = r.external_id
                     AND o.address = r.address
                    WHERE r.id = ? AND r.telegram_id = ? AND r.is_active = 1 AND o.id = ?
                    """, (tracking_id, telegram_id, observation_id),
                ).fetchone()
                if row is None or row["availability"] != "in_stock":
                    return None
                raw_target = row["target_price_decimal"] if row["target_price_decimal"] is not None else row["target_price"]
                if raw_target is None:
                    return None
                try:
                    target, price = Decimal(str(raw_target)), Decimal(row["price"])
                except (ArithmeticError, TypeError, ValueError):
                    return None
                if not target.is_finite() or target <= 0 or not price.is_finite() or price > target:
                    return None
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO price_alert_deliveries (tracking_id, observation_id) VALUES (?, ?)",
                    (tracking_id, observation_id),
                )
                return int(cursor.lastrowid) if cursor.rowcount else None

    def get_price_alert_user_ids(self) -> list[int]:
        """List users with pending price-alert deliveries."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT r.telegram_id
                FROM price_alert_deliveries AS d
                JOIN price_tracking AS r ON r.id = d.tracking_id
                WHERE d.status = 'pending'
                ORDER BY r.telegram_id
                """
            ).fetchall()
        return [int(row["telegram_id"]) for row in rows]

    def get_pending_price_alerts(self, telegram_id: int) -> list[dict]:
        """Return pending deliveries belonging to one Telegram user."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT d.id AS delivery_id, d.tracking_id, d.observation_id,
                       r.product_query, r.target_price, r.target_price_decimal, r.provider, r.external_id,
                       r.address, o.price, o.old_price, o.currency, o.observed_at
                FROM price_alert_deliveries AS d
                JOIN price_tracking AS r ON r.id = d.tracking_id
                JOIN price_observations AS o ON o.id = d.observation_id
                WHERE r.telegram_id = ? AND d.status = 'pending'
                ORDER BY d.id
                """,
                (telegram_id,),
            ).fetchall()
        return [
            {
                **dict(row),
                "target_price": Decimal(row["target_price_decimal"]) if row["target_price_decimal"] is not None else Decimal(str(row["target_price"])),
                "price": Decimal(row["price"]),
                "old_price": Decimal(row["old_price"]) if row["old_price"] is not None else None,
            }
            for row in rows
        ]

    def mark_price_alert_sent(self, telegram_id: int, delivery_id: int) -> bool:
        """Mark a queued alert sent after Telegram confirms successful delivery."""
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    UPDATE price_alert_deliveries
                    SET status = 'sent', sent_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND status = 'pending'
                      AND tracking_id IN (
                          SELECT id FROM price_tracking WHERE telegram_id = ?
                      )
                    """,
                    (delivery_id, telegram_id),
                )
        return cursor.rowcount > 0

    def deactivate_price_tracking(self, telegram_id: int, tracking_id: int) -> bool:
        """Deactivate only a rule owned by the given user."""
        with closing(self.connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    UPDATE price_tracking SET is_active = 0
                    WHERE id = ? AND telegram_id = ? AND is_active = 1
                    """,
                    (tracking_id, telegram_id),
                )
        return cursor.rowcount > 0

    def _ensure_user(self, telegram_id: int) -> None:
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    "INSERT OR IGNORE INTO users (telegram_id) VALUES (?)",
                    (telegram_id,),
                )
