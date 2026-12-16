import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from catalog import best_discounts, best_prices, is_fresh, savings_amount
from providers.base import Availability, DiscountKind, Product


class CatalogRankingTests(unittest.TestCase):
    def offer(self, name, price, **kwargs):
        kwargs.setdefault("address", "Main street")
        return Product(
            provider=kwargs.pop("provider", "Shop"),
            external_id=kwargs.pop("external_id", name),
            name=name,
            price=Decimal(price),
            availability=kwargs.pop("availability", Availability.IN_STOCK),
            **kwargs,
        )

    def test_best_prices_sort_only_in_stock_address_eligible_offers(self):
        products = [
            self.offer("Expensive", "120"),
            self.offer("Cheap", "80"),
            self.offer("Unknown stock", "1", availability=Availability.UNKNOWN),
            self.offer("Other address", "2", address="Other street"),
        ]
        self.assertEqual(
            [p.name for p in best_prices(products, "Main street")],
            ["Cheap", "Expensive"],
        )

    def test_stale_offer_is_excluded_from_best_prices(self):
        old = self.offer(
            "Old offer", "1",
            observed_at=datetime.now(timezone.utc) - timedelta(hours=25),
        )
        fresh = self.offer("Fresh offer", "10")
        self.assertEqual(
            [p.name for p in best_prices([old, fresh], "Main street")],
            ["Fresh offer"],
        )

    def test_offer_at_freshness_boundary_is_accepted(self):
        now = datetime.now(timezone.utc)
        product = self.offer(
            "Boundary offer", "10",
            observed_at=now - timedelta(hours=24),
        )
        self.assertTrue(is_fresh(product, now=now))

    def test_future_dated_offer_is_rejected(self):
        now = datetime.now(timezone.utc)
        product = self.offer(
            "Future offer", "10",
            observed_at=now + timedelta(minutes=1),
        )
        self.assertFalse(is_fresh(product, now=now))

    def test_naive_comparison_time_is_rejected(self):
        product = self.offer("Offer", "10")
        with self.assertRaises(ValueError):
            is_fresh(product, now=datetime(2026, 1, 1))

    def test_discount_requires_explicit_public_sale_classification(self):
        products = [
            self.offer(
                "Public sale", "70", old_price=Decimal("100"),
                discount_kind=DiscountKind.SALE,
            ),
            self.offer(
                "Unclassified old price", "1", old_price=Decimal("100"),
                discount_kind=DiscountKind.NONE,
            ),
            self.offer(
                "Coupon", "10", old_price=Decimal("100"),
                discount_kind=DiscountKind.COUPON,
            ),
        ]
        self.assertEqual(
            [p.name for p in best_discounts(products, "Main street")],
            ["Public sale"],
        )

    def test_savings_amount_requires_old_price_above_current_price(self):
        valid = self.offer(
            "Sale", "70", old_price=Decimal("100"),
            discount_kind=DiscountKind.SALE,
        )
        invalid = self.offer(
            "No reduction", "100", old_price=Decimal("90"),
            discount_kind=DiscountKind.SALE,
        )
        self.assertEqual(savings_amount(valid), Decimal("30"))
        self.assertIsNone(savings_amount(invalid))

    def test_multi_buy_discount_requires_and_displays_eligibility(self):
        products = [
            self.offer(
                "Multi-buy", "80",
                old_price=Decimal("100"),
                discount_kind=DiscountKind.MULTIBUY,
                discount_eligibility="от 2 штук",
            ),
            self.offer(
                "Unspecified multi-buy", "70",
                old_price=Decimal("100"),
                discount_kind=DiscountKind.MULTIBUY,
            ),
        ]
        self.assertEqual(
            [p.name for p in best_discounts(products, "Main street")],
            ["Multi-buy"],
        )
        self.assertEqual(savings_amount(products[0]), Decimal("20"))

    def test_best_discounts_rank_by_absolute_savings(self):
        products = [
            self.offer(
                "Save 20", "80", old_price=Decimal("100"),
                discount_kind=DiscountKind.SALE,
            ),
            self.offer(
                "Save 50", "50", old_price=Decimal("100"),
                discount_kind=DiscountKind.SALE,
            ),
        ]
        self.assertEqual(
            [p.name for p in best_discounts(products, "Main street")],
            ["Save 50", "Save 20"],
        )


if __name__ == "__main__":
    unittest.main()
