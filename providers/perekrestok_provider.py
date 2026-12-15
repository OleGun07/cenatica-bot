"""Perekrestok provider boundary.

The transport is injected by the application. This module deliberately does
not implement HTTP access, session handling, or retailer endpoint discovery.
"""
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from providers.base import Product
from providers.perekrestok import parse_catalog


CatalogFetcher = Callable[[str], Awaitable[Any]]


class PerekrestokProvider:
    """Normalize a caller-supplied catalog response for one delivery address."""

    name = "Перекрёсток"

    def __init__(
        self,
        fetch_catalog: CatalogFetcher,
        *,
        items_key: str = "products",
        field_map: Mapping[str, str] | None = None,
        price_unit: str = "rubles",
    ) -> None:
        if not callable(fetch_catalog):
            raise TypeError("fetch_catalog must be callable")
        if price_unit not in {"rubles", "kopecks"}:
            raise ValueError("price_unit must be 'rubles' or 'kopecks'")
        self._fetch_catalog = fetch_catalog
        self._items_key = items_key
        self._field_map = dict(field_map) if field_map else None
        self._price_unit = price_unit

    async def search(self, query: str, address: str) -> list[Product]:
        """Fetch address-scoped data and optionally filter by product name."""
        normalized_address = address.strip()
        if not normalized_address:
            raise ValueError("address is required for Perekrestok catalog lookup")

        payload = await self._fetch_catalog(normalized_address)
        products = parse_catalog(
            payload,
            address=normalized_address,
            items_key=self._items_key,
            field_map=self._field_map,
            price_unit=self._price_unit,
        )
        normalized_query = " ".join(query.casefold().split())
        if not normalized_query:
            return products
        return [
            product for product in products
            if normalized_query in " ".join(product.name.casefold().split())
        ]
