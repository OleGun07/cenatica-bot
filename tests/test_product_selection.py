import unittest

from product_selection import selected_product_key


class ProductSelectionTests(unittest.TestCase):
    def test_same_provider_sku_has_stable_key(self):
        first = selected_product_key("Shop A", "sku-123")
        second = selected_product_key("Shop A", "sku-123")
        self.assertEqual(first, second)

    def test_different_provider_skus_have_different_keys(self):
        self.assertNotEqual(
            selected_product_key("Shop A", "sku-123"),
            selected_product_key("Shop B", "sku-123"),
        )

    def test_provider_case_is_normalized(self):
        self.assertEqual(
            selected_product_key("SHOP A", "sku-123"),
            selected_product_key("shop a", "sku-123"),
        )

    def test_empty_identity_parts_are_rejected(self):
        with self.assertRaises(ValueError):
            selected_product_key("", "sku-123")
        with self.assertRaises(ValueError):
            selected_product_key("Shop A", " ")


if __name__ == "__main__":
    unittest.main()
