"""Explicit, reviewable mapping from provider SKU IDs to shared products.

No title-based or fuzzy matching is performed. A mapping must be added only
after confirming the exact variant, brand and package size.
"""
from dataclasses import dataclass

from providers.base import Product


@dataclass(frozen=True)
class ProviderProductId:
    provider: str
    external_id: str

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ValueError("provider must not be empty")
        if not self.external_id.strip():
            raise ValueError("external_id must not be empty")


class ProductIdentityMap:
    """Resolve provider-specific product IDs using explicit mappings."""

    def __init__(
        self,
        mappings: dict[ProviderProductId, str] | None = None,
    ) -> None:
        self._mappings: dict[ProviderProductId, str] = {}
        for source, canonical_id in (mappings or {}).items():
            self.register(source.provider, source.external_id, canonical_id)

    def register(
        self,
        provider: str,
        external_id: str,
        canonical_id: str,
    ) -> None:
        source = ProviderProductId(provider.strip(), external_id.strip())
        if not canonical_id or not canonical_id.strip():
            raise ValueError("canonical_id must not be empty")
        canonical_id = canonical_id.strip()
        current = self._mappings.get(source)
        if current is not None and current != canonical_id:
            raise ValueError(
                f"mapping already exists for {source.provider}:{source.external_id}"
            )
        self._mappings[source] = canonical_id

    def resolve_ids(self, provider: str, external_id: str) -> str | None:
        """Return a canonical ID only when an exact mapping exists."""
        if not provider.strip() or not external_id.strip():
            return None
        return self._mappings.get(
            ProviderProductId(provider.strip(), external_id.strip())
        )

    def resolve(self, product: Product) -> str | None:
        return self.resolve_ids(product.provider, product.external_id)

    def __len__(self) -> int:
        return len(self._mappings)
