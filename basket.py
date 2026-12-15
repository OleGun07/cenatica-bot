"""Comparable basket totals across providers.

A line is matched by an explicit shared product_key. Names are never used as
proof that two products are identical.
"""
from dataclasses import dataclass
from decimal import Decimal

from catalog import is_comparable
from providers.base import Product


@dataclass(frozen=True)
class BasketItem:
    product_key: str
    quantity: Decimal = Decimal("1")

    def __post_init__(self) -> None:
        if not self.product_key.strip():
            raise ValueError("product_key must not be empty")
        if not self.quantity.is_finite() or self.quantity <= 0:
            raise ValueError("quantity must be a finite positive amount")


@dataclass(frozen=True)
class ProviderBasket:
    provider: str
    total: Decimal | None
    currency: str
    lines: tuple[tuple[str, Decimal], ...]
    missing_product_keys: tuple[str, ...]


def compare_basket(
    items: list[BasketItem],
    offers: list[tuple[str, Product]],
    address: str,
) -> list[ProviderBasket]:
    """Compare baskets per provider; incomplete baskets have no total.

    offers are (product_key, Product) pairs. The product_key must be assigned
    by a trusted catalog mapping, not inferred from a similar product name.
    """
    if not items:
        return []

    providers = sorted({product.provider for _, product in offers})
    results: list[ProviderBasket] = []

    for provider in providers:
        provider_offers = [
            (key, product) for key, product in offers
            if product.provider == provider and is_comparable(product, address)
        ]
        currencies = {product.currency for _, product in provider_offers}
        if len(currencies) > 1:
            continue
        currency = next(iter(currencies), "RUB")

        selected: list[tuple[str, Decimal]] = []
        missing: list[str] = []
        subtotal = Decimal("0")

        for item in items:
            candidates = [
                product for key, product in provider_offers
                if key == item.product_key and product.currency == currency
            ]
            if not candidates:
                missing.append(item.product_key)
                continue
            offer = min(candidates, key=lambda product: product.price)
            line_total = offer.price * item.quantity
            subtotal += line_total
            selected.append((item.product_key, line_total))

        results.append(
            ProviderBasket(
                provider=provider,
                total=None if missing else subtotal,
                currency=currency,
                lines=tuple(selected),
                missing_product_keys=tuple(missing),
            )
        )

    return sorted(
        results,
        key=lambda result: (
            bool(result.missing_product_keys),
            result.total if result.total is not None else Decimal("Infinity"),
            result.provider.casefold(),
        ),
    )
