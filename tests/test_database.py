import asyncio
import tempfile
import unittest
from pathlib import Path

from database import Database
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from providers.base import Availability, DiscountKind, Product
from providers.sqlite_catalog import SQLiteCatalogProvider


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_product(self, *, price="99.90", observed_at=None, address="Москва"):
        return Product(
            provider="perekrestok", external_id="sku-1", name="Молоко 1 л",
            price=Decimal(price), old_price=Decimal("119.90"),
            availability=Availability.IN_STOCK, address=address,
            observed_at=observed_at or datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            discount_kind=DiscountKind.SALE,
        )

    def test_price_observation_can_be_saved_and_read(self):
        self.assertTrue(self.database.record_price_observation(self.make_product()))
        history = self.database.get_price_history("perekrestok", "sku-1", "Москва")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["price"], Decimal("99.90"))
        self.assertEqual(history[0]["old_price"], Decimal("119.90"))

    def test_duplicate_price_observation_is_ignored(self):
        product = self.make_product()
        self.assertTrue(self.database.record_price_observation(product))
        self.assertFalse(self.database.record_price_observation(product))
        self.assertEqual(len(self.database.get_price_history("perekrestok", "sku-1", "Москва")), 1)

    def test_latest_offer_uses_actual_time_across_timezone_offsets(self):
        address = "Москва, Строгинский бульвар, 1"
        earlier = self.make_product(
            price="100",
            address=address,
            observed_at=datetime(
                2026, 12, 16, 12, 0,
                tzinfo=timezone(timedelta(hours=3)),
            ),
        )
        later = self.make_product(
            price="90",
            address=address,
            observed_at=datetime(2026, 12, 16, 9, 30, tzinfo=timezone.utc),
        )
        self.database.save_catalog_offer(earlier)
        self.database.save_catalog_offer(later)
        rows = self.database.search_address_offers(address)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price"], Decimal("90"))
        self.assertTrue(rows[0]["observed_at"].endswith("+00:00"))

    def test_multi_buy_condition_survives_catalog_round_trip(self):
        address = "Москва, Строгинский бульвар, 1"
        product = Product(
            provider="perekrestok",
            external_id="multi-buy-1",
            name="Йогурт",
            price=Decimal("80"),
            old_price=Decimal("100"),
            availability=Availability.IN_STOCK,
            address=address,
            observed_at=datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            discount_kind=DiscountKind.MULTIBUY,
            discount_eligibility="от 2 штук",
        )
        self.database.save_catalog_offer(product)
        provider = SQLiteCatalogProvider(self.database, provider="perekrestok")
        loaded = asyncio.run(provider.search("", address))
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].discount_kind, DiscountKind.MULTIBUY)
        self.assertEqual(loaded[0].discount_eligibility, "от 2 штук")

    def test_price_history_is_isolated_by_exact_address(self):
        self.database.record_price_observation(self.make_product(address="Москва, дом 1"))
        self.database.record_price_observation(self.make_product(address="Москва, дом 2"))
        self.assertEqual(len(self.database.get_price_history("perekrestok", "sku-1", "Москва, дом 1")), 1)
        self.assertEqual(self.database.get_price_history("perekrestok", "sku-1", "Москва, дом 2")[0]["price"], Decimal("99.90"))

    def test_price_history_limit_is_validated(self):
        with self.assertRaises(ValueError):
            self.database.get_price_history("perekrestok", "sku-1", "Москва", limit=0)

    def test_address_is_missing_for_new_user(self):
        self.assertIsNone(self.database.get_address(123))

    def test_address_can_be_saved_and_read(self):
        self.database.save_address(123, "Москва, Тверская, 10с1")
        self.assertEqual(self.database.get_address(123), "Москва, Тверская, 10с1")

    def test_address_update_replaces_previous_value(self):
        self.database.save_address(123, "Москва, Тверская, 10с1")
        self.database.save_address(123, "Москва, Арбат, 5")
        self.assertEqual(self.database.get_address(123), "Москва, Арбат, 5")

    def test_schema_initialization_is_repeatable(self):
        self.database.initialize()
        self.database.initialize()
        self.database.save_address(456, "Москва, Петровка, 1")
        self.assertEqual(self.database.get_address(456), "Москва, Петровка, 1")

    def test_save_catalog_offer_writes_product_and_address_price(self):
        product = self.make_product()
        self.assertTrue(self.database.save_catalog_offer(product))
        self.assertFalse(self.database.save_catalog_offer(product))
        catalog = self.database.search_catalog_products(
            provider="perekrestok", query="Молоко"
        )
        history = self.database.get_price_history(
            "perekrestok", "sku-1", "Москва"
        )
        self.assertEqual(len(catalog), 1)
        self.assertEqual(catalog[0]["name"], "Молоко 1 л")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["price"], Decimal("99.90"))

    def test_save_catalog_offer_rejects_missing_address(self):
        product = self.make_product(address=None)
        with self.assertRaises(ValueError):
            self.database.save_catalog_offer(product)
        self.assertEqual(
            self.database.search_catalog_products(provider="perekrestok"), []
        )

    def test_address_offer_search_uses_latest_price_for_exact_address(self):
        first = self.make_product(price="100", observed_at=datetime(
            2026, 12, 15, 10, 0, tzinfo=timezone.utc
        ))
        latest = self.make_product(price="85", observed_at=datetime(
            2026, 12, 16, 10, 0, tzinfo=timezone.utc
        ))
        other_address = self.make_product(
            price="70", address="Москва, Строгинский бульвар, 2"
        )
        self.database.save_catalog_offer(first)
        self.database.save_catalog_offer(latest)
        self.database.save_catalog_offer(other_address)
        rows = self.database.search_address_offers(
            "Москва", query="Молоко"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price"], Decimal("85"))

    def test_address_offer_search_filters_provider(self):
        product = self.make_product()
        self.database.save_catalog_offer(product)
        rows = self.database.search_address_offers(
            "Москва", provider="another-provider"
        )
        self.assertEqual(rows, [])

    def test_existing_catalog_table_is_migrated_with_brand_and_category(self):
        legacy_path = Path(self.temp_dir.name) / "legacy_catalog.db"
        legacy = Database(str(legacy_path))
        with legacy.connect() as connection:
            connection.execute("""
                CREATE TABLE catalog_products (
                    provider TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    quantity TEXT,
                    product_url TEXT,
                    currency TEXT NOT NULL DEFAULT 'RUB',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    PRIMARY KEY(provider, external_id)
                )
            """)
            connection.execute("""
                INSERT INTO catalog_products
                (provider, external_id, name, first_seen_at, last_seen_at)
                VALUES ('perekrestok', 'old-1', 'Молоко', '2026-12-15', '2026-12-15')
            """)
        legacy.initialize()
        columns = {
            row["name"]
            for row in legacy.connect().execute("PRAGMA table_info(catalog_products)")
        }
        self.assertTrue({"brand", "category_id", "category_name"}.issubset(columns))
        legacy.upsert_catalog_product(
            "perekrestok", "new-1", "Хлеб", brand="Бренд", category_id="bread"
        )
        self.assertEqual(
            legacy.search_catalog_products(query="Хлеб")[0]["brand"], "Бренд"
        )

    def test_catalog_product_can_be_inserted_and_searched(self):
        self.database.upsert_catalog_product(
            "perekrestok", "sku-1", "Молоко 3,2% 1 л",
            brand="Домик в деревне", quantity="1 л",
            category_id="milk", category_name="Молочные продукты",
        )
        rows = self.database.search_catalog_products("Молоко", provider="perekrestok")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["external_id"], "sku-1")
        self.assertEqual(rows[0]["brand"], "Домик в деревне")

    def test_catalog_product_refresh_preserves_first_seen(self):
        self.database.upsert_catalog_product(
            "perekrestok", "sku-1", "Молоко", observed_at="2026-12-15T10:00:00+00:00"
        )
        self.database.upsert_catalog_product(
            "perekrestok", "sku-1", "Молоко 1 л", observed_at="2026-12-16T10:00:00+00:00"
        )
        row = self.database.search_catalog_products(provider="perekrestok")[0]
        self.assertEqual(row["first_seen_at"], "2026-12-15T10:00:00+00:00")
        self.assertEqual(row["last_seen_at"], "2026-12-16T10:00:00+00:00")
        self.assertEqual(row["name"], "Молоко 1 л")

    def test_catalog_search_paginates_and_filters_category(self):
        self.database.upsert_catalog_product(
            "perekrestok", "sku-1", "Молоко", category_id="milk"
        )
        self.database.upsert_catalog_product(
            "perekrestok", "sku-2", "Хлеб", category_id="bread"
        )
        rows = self.database.search_catalog_products(category_id="milk", limit=1, offset=0)
        self.assertEqual([row["external_id"] for row in rows], ["sku-1"])

    def test_catalog_sync_run_records_completeness(self):
        run_id = self.database.start_catalog_sync(
            "perekrestok", "Москва, Строгинский бульвар, 1",
            "2026-12-16T10:00:00+00:00",
        )
        self.database.finish_catalog_sync(
            run_id, finished_at="2026-12-16T10:05:00+00:00",
            pages_read=12, products_seen=420, unique_products=415,
            complete=True, stopped_reason="end_of_catalog",
        )
        latest = self.database.get_latest_catalog_sync(
            "perekrestok", "Москва, Строгинский бульвар, 1"
        )
        self.assertEqual(latest["unique_products"], 415)
        self.assertEqual(latest["complete"], 1)
        self.assertEqual(latest["stopped_reason"], "end_of_catalog")

    def test_product_identity_mapping_can_be_saved_and_resolved(self):
        self.database.register_product_identity(
            "Shop A", "sku-100", "milk-brand-a-1l"
        )
        self.assertEqual(
            self.database.resolve_product_identity("Shop A", "sku-100"),
            "milk-brand-a-1l",
        )

    def test_same_canonical_product_can_map_to_multiple_provider_skus(self):
        self.database.register_product_identity("Shop A", "sku-100", "milk-1l")
        self.database.register_product_identity("Shop B", "sku-200", "milk-1l")
        self.assertEqual(
            self.database.resolve_product_identity("Shop B", "sku-200"),
            "milk-1l",
        )

    def test_unknown_product_identity_returns_none(self):
        self.assertIsNone(
            self.database.resolve_product_identity("Shop A", "unknown")
        )

    def test_conflicting_product_identity_mapping_is_rejected(self):
        self.database.register_product_identity("Shop A", "sku-100", "milk-1l")
        with self.assertRaises(ValueError):
            self.database.register_product_identity(
                "Shop A", "sku-100", "different-product"
            )

    def test_blank_product_identity_values_are_rejected(self):
        with self.assertRaises(ValueError):
            self.database.register_product_identity("Shop A", "sku-100", " ")

    def test_product_identity_mapping_survives_database_reinitialization(self):
        self.database.register_product_identity("Shop A", "sku-100", "milk-1l")
        self.database.initialize()
        self.assertEqual(
            self.database.resolve_product_identity("Shop A", "sku-100"),
            "milk-1l",
        )

    def test_favorite_can_be_added_listed_and_removed(self):
        self.assertTrue(self.database.add_favorite(123, "milk-1l", "Молоко 1 л"))
        self.assertFalse(self.database.add_favorite(123, "milk-1l", "Молоко 1 л"))
        self.assertEqual(
            self.database.get_favorites(123),
            [{"product_key": "milk-1l", "product_name": "Молоко 1 л"}],
        )
        self.assertTrue(self.database.remove_favorite(123, "milk-1l"))
        self.assertFalse(self.database.remove_favorite(123, "milk-1l"))
        self.assertEqual(self.database.get_favorites(123), [])

    def test_favorites_are_isolated_by_user(self):
        self.database.add_favorite(123, "milk-1l", "Молоко 1 л")
        self.assertEqual(self.database.get_favorites(456), [])

    def test_existing_favorites_schema_is_migrated(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.db"
        legacy = Database(str(legacy_path))
        with legacy.connect() as connection:
            connection.execute(
                """
                CREATE TABLE users (
                    telegram_id INTEGER PRIMARY KEY,
                    address TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE favorites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_id INTEGER NOT NULL,
                    product_key TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(telegram_id, product_key),
                    FOREIGN KEY(telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute("INSERT INTO users (telegram_id) VALUES (123)")
            connection.execute(
                "INSERT INTO favorites (telegram_id, product_key) VALUES (123, 'legacy-key')"
            )
        legacy.initialize()
        self.assertEqual(
            legacy.get_favorites(123),
            [{"product_key": "legacy-key", "product_name": ""}],
        )
        self.assertTrue(legacy.add_favorite(123, "new-key", "Новый товар"))

    def test_favorite_name_can_be_refreshed(self):
        self.database.add_favorite(123, "milk-1l", "Молоко")
        self.database.add_favorite(123, "milk-1l", "Молоко 1 л")
        self.assertEqual(
            self.database.get_favorites(123)[0]["product_name"], "Молоко 1 л"
        )

    def test_blank_favorite_key_is_rejected(self):
        with self.assertRaises(ValueError):
            self.database.add_favorite(123, " ")

    def test_basket_item_can_be_added_and_read(self):
        self.database.add_basket_item(123, "milk_1l", "2")
        self.assertEqual(
            self.database.get_basket(123),
            [{"product_key": "milk_1l", "quantity": "2"}],
        )

    def test_adding_same_item_updates_quantity(self):
        self.database.add_basket_item(123, "milk_1l", "1")
        self.database.add_basket_item(123, "milk_1l", "3")
        self.assertEqual(self.database.get_basket(123)[0]["quantity"], "3")

    def test_quantity_can_be_updated_for_existing_item(self):
        self.database.add_basket_item(123, "milk_1l", "1")
        self.assertTrue(self.database.update_basket_quantity(123, "milk_1l", "2.5"))
        self.assertEqual(self.database.get_basket(123)[0]["quantity"], "2.5")

    def test_quantity_update_returns_false_for_missing_item(self):
        self.assertFalse(self.database.update_basket_quantity(123, "missing", "2"))

    def test_basket_items_are_isolated_by_user(self):
        self.database.add_basket_item(123, "milk_1l")
        self.assertEqual(self.database.get_basket(456), [])

    def test_basket_item_can_be_removed(self):
        self.database.add_basket_item(123, "milk_1l")
        self.assertTrue(self.database.remove_basket_item(123, "milk_1l"))
        self.assertFalse(self.database.remove_basket_item(123, "milk_1l"))
        self.assertEqual(self.database.get_basket(123), [])

    def test_basket_can_be_cleared(self):
        self.database.add_basket_item(123, "milk_1l")
        self.database.add_basket_item(123, "bread")
        self.database.clear_basket(123)
        self.assertEqual(self.database.get_basket(123), [])


    def test_address_offer_search_filters_by_category(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from providers.base import Availability, Product
        common = dict(
            provider="perekrestok", price=Decimal("100"),
            availability=Availability.IN_STOCK,
            address="Москва, Строгинский бульвар, 1",
            observed_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
        )
        self.database.save_catalog_offer(Product(
            external_id="milk-1", name="Молоко", category_id="dairy",
            category_name="Молочные продукты", **common
        ))
        self.database.save_catalog_offer(Product(
            external_id="bread-1", name="Хлеб", category_id="bakery",
            category_name="Хлеб и выпечка", **common
        ))
        rows = self.database.search_address_offers(
            "Москва, Строгинский бульвар, 1", category_id="dairy"
        )
        self.assertEqual([row["external_id"] for row in rows], ["milk-1"])

    def test_address_categories_list_only_categories_with_address_offers(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from providers.base import Availability, Product
        self.database.save_catalog_offer(Product(
            provider="perekrestok", external_id="milk-1", name="Молоко",
            price=Decimal("100"), availability=Availability.IN_STOCK,
            address="Москва, Строгинский бульвар, 1",
            observed_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
            category_id="dairy", category_name="Молочные продукты",
        ))
        categories = self.database.list_address_categories(
            "Москва, Строгинский бульвар, 1"
        )
        self.assertEqual(len(categories), 1)
        self.assertEqual(categories[0]["category_id"], "dairy")
        self.assertEqual(categories[0]["product_count"], 1)
        self.assertEqual(
            self.database.list_address_categories("Москва, Тверская, 1"), []
        )

    def test_public_snapshot_freshness_is_classified(self):
        from database import _public_freshness
        now = datetime.now(timezone.utc)
        self.assertEqual(_public_freshness(now.isoformat()), "fresh")
        self.assertEqual(_public_freshness((now - timedelta(days=3)).isoformat()), "outdated")
        self.assertEqual(_public_freshness((now - timedelta(days=10)).isoformat()), "archive")
        self.assertEqual(_public_freshness("not-a-date"), "unknown")

if __name__ == "__main__":
    unittest.main()
