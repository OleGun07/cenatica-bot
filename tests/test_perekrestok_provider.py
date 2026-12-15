import unittest
from unittest.mock import AsyncMock
from decimal import Decimal

from catalog import Catalog
from providers.perekrestok_provider import PerekrestokProvider


class PerekrestokProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_fetcher_receives_address_and_products_are_normalized(self):
        fetcher = AsyncMock(return_value={"products": [
            {"id": "1", "name": "Молоко 3,2%", "price": "89.90"},
            {"id": "2", "name": "Хлеб", "price": "55.00"},
        ]})
        provider = PerekrestokProvider(fetcher)

        products = await provider.search("", "Москва, Тверская, 10с1")

        fetcher.assert_awaited_once_with("Москва, Тверская, 10с1")
        self.assertEqual(len(products), 2)
        self.assertEqual(products[0].address, "Москва, Тверская, 10с1")
        self.assertEqual(products[0].price, Decimal("89.90"))

    async def test_search_filters_normalized_product_names(self):
        fetcher = AsyncMock(return_value={"products": [
            {"id": "1", "name": "Молоко 3,2%", "price": "89.90"},
            {"id": "2", "name": "Хлеб", "price": "55.00"},
        ]})
        provider = PerekrestokProvider(fetcher)

        products = await provider.search("  МОЛОКО   3,2% ", "Москва")

        self.assertEqual([product.external_id for product in products], ["1"])

    async def test_empty_address_is_rejected_before_fetch(self):
        fetcher = AsyncMock()
        provider = PerekrestokProvider(fetcher)

        with self.assertRaises(ValueError):
            await provider.search("молоко", "  ")

        fetcher.assert_not_awaited()

    async def test_provider_works_through_shared_catalog(self):
        fetcher = AsyncMock(return_value={"products": [
            {
                "id": "1", "name": "Молоко", "price": "89.90",
                "availability": "available",
            },
            {
                "id": "2", "name": "Хлеб", "price": "55.00",
                "availability": "available",
            },
        ]})
        provider = PerekrestokProvider(fetcher)
        catalog = Catalog([provider])

        products = await catalog.search("молоко", "Москва, Тверская, 10с1")

        self.assertEqual([product.name for product in products], ["Молоко"])
        self.assertEqual(products[0].address, "Москва, Тверская, 10с1")

    async def test_kopeck_payload_can_be_configured(self):
        fetcher = AsyncMock(return_value={"items": [
            {"plu": 123, "title": "Йогурт", "cost": 10499},
        ]})
        provider = PerekrestokProvider(
            fetcher,
            items_key="items",
            field_map={"id": "plu", "name": "title", "price": "cost"},
            price_unit="kopecks",
        )

        products = await provider.search("йогурт", "Москва")

        self.assertEqual(products[0].price, Decimal("104.99"))


if __name__ == "__main__":
    unittest.main()
