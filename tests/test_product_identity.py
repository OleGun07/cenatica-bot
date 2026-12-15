import unittest
from decimal import Decimal

from product_identity import ProductIdentityMap, ProviderProductId
from providers.base import Product


class ProductIdentityMapTests(unittest.TestCase):
    def setUp(self):
        self.mapping = ProductIdentityMap()
        self.mapping.register("Shop A", "sku-100", "milk-brand-a-1l")
        self.mapping.register("Shop B", "00042", "milk-brand-a-1l")

    def test_exact_provider_ids_resolve_to_same_canonical_product(self):
        self.assertEqual(
            self.mapping.resolve_ids("Shop A", "sku-100"),
            "milk-brand-a-1l",
        )
        self.assertEqual(
            self.mapping.resolve_ids("Shop B", "00042"),
            "milk-brand-a-1l",
        )

    def test_unknown_provider_or_external_id_does_not_resolve(self):
        self.assertIsNone(self.mapping.resolve_ids("Shop C", "sku-100"))
        self.assertIsNone(self.mapping.resolve_ids("Shop A", "unknown"))

    def test_same_external_id_in_different_shops_is_not_assumed_identical(self):
        self.assertIsNone(self.mapping.resolve_ids("Shop B", "sku-100"))

    def test_product_resolution_uses_provider_and_external_id(self):
        product = Product(
            provider="Shop A",
            external_id="sku-100",
            name="Молоко 3,2%, 1 л",
            price=Decimal("89.90"),
        )
        self.assertEqual(self.mapping.resolve(product), "milk-brand-a-1l")

    def test_conflicting_mapping_is_rejected(self):
        with self.assertRaises(ValueError):
            self.mapping.register("Shop A", "sku-100", "another-product")

    def test_identical_mapping_is_idempotent(self):
        self.mapping.register("Shop A", "sku-100", "milk-brand-a-1l")
        self.assertEqual(len(self.mapping), 2)

    def test_blank_canonical_id_is_rejected(self):
        with self.assertRaises(ValueError):
            self.mapping.register("Shop A", "sku-200", " ")

    def test_mapping_constructor_uses_explicit_keys(self):
        mapping = ProductIdentityMap({
            ProviderProductId("Shop A", "sku-1"): "bread-400g",
        })
        self.assertEqual(mapping.resolve_ids("Shop A", "sku-1"), "bread-400g")


if __name__ == "__main__":
    unittest.main()
