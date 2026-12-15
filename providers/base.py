"""Interfaces and normalized product model for catalog providers."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Product:
    provider: str
    external_id: str
    name: str
    price: int
    old_price: int | None = None
    quantity: str | None = None
    product_url: str | None = None

    @property
    def discount_percent(self) -> int | None:
        if self.old_price is None or self.old_price <= self.price or self.old_price <= 0:
            return None
        return round((1 - self.price / self.old_price) * 100)


class CatalogProvider(Protocol):
    name: str

    async def search(self, query: str, address: str) -> list[Product]:
        """Return verified products available for the supplied address."""
        ...
