import unittest
from decimal import Decimal

from basket import BasketItem, compare_basket
from providers.base import Availability, Product


class BasketComparisonTests(unittest.TestCase):
    def offer(self, provider, external_id, price, **kwargs):
        kwargs.setdefault("address", "Moscow")
        return Product(
            provider=provider,
            external_id=external_id,
            name=kwargs.pop("name", external_id),
            price=Decimal(price),
            availability=Availability.IN_STOCK,
            **kwargs,
        )

    def test_compares_complete_baskets_without_mixing_providers(self):
        items = [BasketItem("milk"), BasketItem("bread")]
        offers = [
            ("milk", self.offer("Shop A", "m1", "80")),
            ("bread", self.offer("Shop A", "b1", "40")),
            ("milk", self.offer("Shop B", "m2", "75")),
            ("bread", self.offer("Shop B", "b2", "50")),
        ]
        result = compare_basket(items, offers, "Moscow")
        self.assertEqual([r.provider for r in result], ["Shop A", "Shop B"])
        self.assertEqual([r.total for r in result], [Decimal("120"), Decimal("125")])

    def test_incomplete_baskets_rank_after_complete(self):
        items = [BasketItem("milk"), BasketItem("eggs")]
        offers = [
            ("milk", self.offer("Complete", "m1", "100")),
            ("milk", self.offer("Partial", "m2", "1")),
        ]
        result = compare_basket(items, offers, "Moscow")
        self.assertEqual(result[0].provider, "Complete")
        self.assertEqual(result[1].missing_product_keys, ("eggs",))

    def test_quantity_multiplies_line_price(self):
        items = [BasketItem("milk", Decimal("2.5"))]
        offers = [("milk", self.offer("Shop", "m1", "80"))]
        result = compare_basket(items, offers, "Moscow")
        self.assertEqual(result[0].total, Decimal("200.0"))

    def test_unknown_stock_is_not_counted(self):
        product = Product(
            provider="Shop", external_id="m1", name="Milk",
            price=Decimal("80"), availability=Availability.UNKNOWN,
        )
        result = compare_basket([BasketItem("milk")], [("milk", product)], "Moscow")
        self.assertEqual(result[0].missing_product_keys, ("milk",))

    def test_similar_names_are_not_matched_without_shared_key(self):
        offers = [("milk_1l_brand_a", self.offer("Shop", "m1", "80", name="Milk"))]
        result = compare_basket([BasketItem("milk_1l_brand_b")], offers, "Moscow")
        self.assertEqual(result[0].missing_product_keys, ("milk_1l_brand_b",))

    def test_empty_basket_returns_no_results(self):
        self.assertEqual(compare_basket([], [], "Moscow"), [])

    def test_invalid_quantity_is_rejected(self):
        with self.assertRaises(ValueError):
            BasketItem("milk", Decimal("0"))


if __name__ == "__main__":
    unittest.main()
