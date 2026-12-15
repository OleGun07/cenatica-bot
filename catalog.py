"""Catalog orchestration. No provider is connected in the initial scaffold."""
from providers.base import CatalogProvider, Product


class Catalog:
    def __init__(self, providers: list[CatalogProvider] | None = None):
        self.providers = providers or []

    @property
    def is_connected(self) -> bool:
        return bool(self.providers)

    async def search(self, query: str, address: str) -> list[Product]:
        results: list[Product] = []
        for provider in self.providers:
            results.extend(await provider.search(query, address))
        return sorted(results, key=lambda item: item.price)

    async def best_discounts(self, address: str) -> list[Product]:
        products: list[Product] = []
        for provider in self.providers:
            products.extend(await provider.search("", address))
        return sorted(
            (item for item in products if item.discount_percent is not None),
            key=lambda item: item.discount_percent or 0,
            reverse=True,
        )
