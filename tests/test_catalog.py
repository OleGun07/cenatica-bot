import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from catalog import Catalog, best_discounts, best_prices, is_comparable, is_fresh
from providers.base import Availability, DiscountKind, Product


class FakeProvider:
    name = "Fake"

    def __init__(self, products):
        self.products = products
        self.calls = []

    async def search(self, query, address):
        self.calls.append((query, address))
        return self.products


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    def make_product(self, name="Milk", price="100", **kwargs):
        kwargs.setdefault("address", "Moscow")
        return Product(
            provider=kwargs.pop("provider", "Shop"),
            external_id=kwargs.pop("external_id", name),
            name=name,
            price=Decimal(price),
            availability=kwargs.pop("availability", Availability.IN_STOCK),
            **kwargs,
        )

    async def test_search_passes_query_and_address_to_each_provider(self):
        provider = FakeProvider([self.make_product(address="Moscow, Tverskaya 10")])
        catalog = Catalog([provider])

        result = await catalog.search("milk", "Moscow, Tverskaya 10")

        self.assertEqual([p.name for p in result], ["Milk"])
        self.assertEqual(provider.calls, [("milk", "Moscow, Tverskaya 10")])

    async def test_search_excludes_unknown_stock_and_other_address(self):
        provider = FakeProvider([
            self.make_product("Available", address="Main street"),
            self.make_product("Unknown", availability=Availability.UNKNOWN, address="Main street"),
            self.make_product("Other address", address="Other street"),
        ])
        result = await Catalog([provider]).search("x", "Main street")
        self.assertEqual([p.name for p in result], ["Available"])

    async def test_disconnected_catalog_returns_empty_results(self):
        catalog = Catalog([])
        self.assertFalse(catalog.is_connected)
        self.assertEqual(await catalog.search("milk", "Moscow"), [])
        self.assertEqual(await catalog.offers("Moscow"), [])
        self.assertEqual(await catalog.best_prices("Moscow"), [])
        self.assertEqual(await catalog.best_discounts("Moscow"), [])

    async def test_provider_results_are_combined(self):
        first = FakeProvider([self.make_product("A", "120", provider="A")])
        second = FakeProvider([self.make_product("B", "80", provider="B")])
        result = await Catalog([first, second]).best_prices("Moscow")
        self.assertEqual([p.name for p in result], ["B", "A"])

    def test_freshness_rejects_stale_and_future_products(self):
        now = datetime(2026, 12, 16, tzinfo=timezone.utc)
        stale = self.make_product(observed_at=now - timedelta(hours=24, seconds=1))
        future = self.make_product(observed_at=now + timedelta(seconds=1))
        self.assertFalse(is_fresh(stale, now=now))
        self.assertFalse(is_fresh(future, now=now))

    def test_offer_at_exact_24_hour_limit_is_fresh(self):
        now = datetime(2026, 12, 16, tzinfo=timezone.utc)
        product = self.make_product(observed_at=now - timedelta(hours=24))
        self.assertTrue(is_fresh(product, now=now))

    def test_public_sale_discount_is_ranked_by_savings(self):
        smaller = self.make_product(
            "Small saving", "80", old_price=Decimal("100"),
            discount_kind=DiscountKind.SALE,
        )
        larger = self.make_product(
            "Large saving", "100", old_price=Decimal("150"),
            discount_kind=DiscountKind.SALE,
        )
        regular = self.make_product(
            "Regular", "50", old_price=Decimal("100"),
            discount_kind=DiscountKind.NONE,
        )
        ranked = best_discounts([smaller, larger, regular], "Moscow")
        self.assertEqual([p.name for p in ranked], ["Large saving", "Small saving"])

    def test_private_offer_is_not_reported_as_public_discount(self):
        personal = self.make_product(
            "Personal", "50", old_price=Decimal("100"),
            discount_kind=DiscountKind.PERSONAL,
        )
        self.assertEqual(best_discounts([personal], "Moscow"), [])

    def test_address_comparison_is_case_insensitive(self):
        product = self.make_product(address="Moscow, Tverskaya 10")
        self.assertTrue(is_comparable(product, "moscow, TVERSKAYA 10"))

    def test_addressless_offer_is_not_comparable(self):
        product = self.make_product(address=None)
        self.assertFalse(is_comparable(product, "Moscow"))

    def test_restricted_discounts_are_excluded_from_comparison(self):
        personal = self.make_product(
            price="50", old_price=Decimal("100"),
            discount_kind=DiscountKind.PERSONAL,
        )
        self.assertFalse(is_comparable(personal, "Moscow"))
        self.assertTrue(is_comparable(personal, "Moscow", include_restricted=True))


if __name__ == "__main__":
    unittest.main()
