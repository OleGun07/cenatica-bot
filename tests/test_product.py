import unittest
from decimal import Decimal

from catalog import best_discounts, best_prices, savings_amount
from providers.base import Availability, DiscountKind, Product


class CatalogRankingTests(unittest.TestCase):
    def offer(self, name, price, **kwargs):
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
