import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from catalog_ingestion import CatalogPage, ingest_full_catalog, sync_full_catalog
from database import Database
import tempfile
from pathlib import Path
from providers.base import Availability, Product
from providers.sqlite_catalog import SQLiteCatalogProvider
from catalog import Catalog


class FakePagedSource:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    async def fetch_catalog_page(self, address, cursor):
        self.calls.append((address, cursor))
        return self.pages[len(self.calls) - 1]


class CatalogIngestionTests(unittest.IsolatedAsyncioTestCase):
    def make_product(self, sku, address="Москва, Строгинский бульвар, 1"):
        return Product(
            provider="perekrestok",
            external_id=sku,
            name=f"Товар {sku}",
            price=Decimal("100"),
            availability=Availability.IN_STOCK,
            address=address,
            observed_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
        )

    async def test_sync_full_catalog_persists_offers_and_completion(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(str(Path(temp_dir) / "cenatica.db"))
            database.initialize()
            source = FakePagedSource([
                CatalogPage([self.make_product("milk-1")], None)
            ])
            result = await sync_full_catalog(
                source, database, "perekrestok",
                "Москва, Строгинский бульвар, 1",
            )
            self.assertTrue(result.complete)
            products = database.search_catalog_products(
                provider="perekrestok"
            )
            prices = database.get_price_history(
                "perekrestok", "milk-1",
                "Москва, Строгинский бульвар, 1",
            )
            sync = database.get_latest_catalog_sync(
                "perekrestok", "Москва, Строгинский бульвар, 1"
            )
            self.assertEqual(len(products), 1)
            self.assertEqual(len(prices), 1)
            self.assertEqual(sync["complete"], 1)
            self.assertEqual(sync["stopped_reason"], "end_of_catalog")

    async def test_sqlite_catalog_provider_returns_address_offers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(str(Path(temp_dir) / "cenatica.db"))
            database.initialize()
            database.save_catalog_offer(self.make_product("sku-1"))
            provider = SQLiteCatalogProvider(database, provider="perekrestok")
            catalog = Catalog([provider])
            results = await catalog.search(
                "Товар", "Москва, Строгинский бульвар, 1"
            )
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].external_id, "sku-1")
            wrong_address = await catalog.search(
                "Товар", "Москва, Тверская, 1"
            )
            self.assertEqual(wrong_address, [])

    async def test_catalog_category_search_returns_only_selected_category(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(str(Path(temp_dir) / "cenatica.db"))
            database.initialize()
            milk = self.make_product("milk-1")
            bread = Product(
                provider="perekrestok", external_id="bread-1", name="Хлеб",
                price=Decimal("100"), availability=Availability.IN_STOCK,
                address="Москва, Строгинский бульвар, 1",
                observed_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
                category_id="bakery", category_name="Хлеб и выпечка",
            )
            milk = Product(
                provider=milk.provider, external_id=milk.external_id, name=milk.name,
                price=milk.price, availability=milk.availability, address=milk.address,
                observed_at=milk.observed_at, category_id="dairy",
                category_name="Молочные продукты",
            )
            database.save_catalog_offer(milk)
            database.save_catalog_offer(bread)
            catalog = Catalog([SQLiteCatalogProvider(database, provider="perekrestok")])
            results = await catalog.search_category(
                "dairy", "Москва, Строгинский бульвар, 1"
            )
            self.assertEqual([product.external_id for product in results], ["milk-1"])
            self.assertEqual(
                catalog.categories("Москва, Строгинский бульвар, 1")[0]["product_count"],
                1,
            )

    async def test_categories_exclude_latest_out_of_stock_offer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(str(Path(temp_dir) / "cenatica.db"))
            database.initialize()
            address = "Москва, Строгинский бульвар, 1"
            observed = datetime.now(timezone.utc)
            product_fields = {
                "provider": "perekrestok",
                "external_id": "milk-1",
                "name": "Молоко 1 л",
                "price": Decimal("100"),
                "address": address,
                "category_id": "dairy",
                "category_name": "Молочные продукты",
            }
            database.save_catalog_offer(Product(
                **product_fields,
                availability=Availability.IN_STOCK,
                observed_at=observed - timedelta(minutes=2),
            ))
            self.assertEqual(len(database.list_address_categories(address)), 1)
            database.save_catalog_offer(Product(
                **product_fields,
                availability=Availability.OUT_OF_STOCK,
                observed_at=observed - timedelta(minutes=1),
            ))
            self.assertEqual(database.list_address_categories(address), [])

    async def test_categories_exclude_stale_offers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(str(Path(temp_dir) / "cenatica.db"))
            database.initialize()
            address = "Москва, Строгинский бульвар, 1"
            database.save_catalog_offer(Product(
                provider="perekrestok",
                external_id="milk-1",
                name="Молоко 1 л",
                price=Decimal("100"),
                availability=Availability.IN_STOCK,
                address=address,
                observed_at=datetime.now(timezone.utc) - timedelta(hours=25),
                category_id="dairy",
                category_name="Молочные продукты",
            ))
            self.assertEqual(database.list_address_categories(address), [])

    async def test_reads_all_pages_until_explicit_end(self):
        source = FakePagedSource([
            CatalogPage([self.make_product("1")], "page-2"),
            CatalogPage([self.make_product("2")], None),
        ])
        saved = []
        result = await ingest_full_catalog(
            source, "Москва, Строгинский бульвар, 1", saved.append
        )
        self.assertTrue(result.complete)
        self.assertEqual(result.stopped_reason, "end_of_catalog")
        self.assertEqual(result.pages_read, 2)
        self.assertEqual(result.unique_products, 2)
        self.assertEqual([p.external_id for p in saved], ["1", "2"])
        self.assertEqual(
            source.calls,
            [
                ("Москва, Строгинский бульвар, 1", None),
                ("Москва, Строгинский бульвар, 1", "page-2"),
            ],
        )

    async def test_duplicate_skus_across_pages_are_saved_once(self):
        source = FakePagedSource([
            CatalogPage([self.make_product("1")], "next"),
            CatalogPage([self.make_product("1"), self.make_product("2")], None),
        ])
        saved = []
        result = await ingest_full_catalog(
            source, "Москва, Строгинский бульвар, 1", saved.append
        )
        self.assertEqual(result.products_seen, 2)
        self.assertEqual([p.external_id for p in saved], ["1", "2"])

    async def test_page_limit_does_not_claim_catalog_is_complete(self):
        source = FakePagedSource([
            CatalogPage([self.make_product("1")], "page-2"),
            CatalogPage([self.make_product("2")], "page-3"),
        ])
        result = await ingest_full_catalog(
            source, "Москва, Строгинский бульвар, 1", lambda _: None, max_pages=2
        )
        self.assertFalse(result.complete)
        self.assertEqual(result.stopped_reason, "page_limit_reached")

    async def test_repeated_cursor_stops_without_claiming_completeness(self):
        source = FakePagedSource([
            CatalogPage([self.make_product("1")], "same"),
            CatalogPage([self.make_product("2")], "same"),
        ])
        result = await ingest_full_catalog(
            source, "Москва, Строгинский бульвар, 1", lambda _: None
        )
        self.assertFalse(result.complete)
        self.assertEqual(result.stopped_reason, "repeated_cursor")

    async def test_rejects_products_for_another_address(self):
        source = FakePagedSource([
            CatalogPage([self.make_product("1", "Москва, Тверская, 1")], None)
        ])
        with self.assertRaisesRegex(ValueError, "does not match"):
            await ingest_full_catalog(
                source, "Москва, Строгинский бульвар, 1", lambda _: None
            )

    async def test_rejects_blank_address_and_invalid_page_limit(self):
        source = FakePagedSource([])
        with self.assertRaises(ValueError):
            await ingest_full_catalog(source, " ", lambda _: None)
        with self.assertRaises(ValueError):
            await ingest_full_catalog(
                source, "Москва", lambda _: None, max_pages=0
            )


if __name__ == "__main__":
    unittest.main()
