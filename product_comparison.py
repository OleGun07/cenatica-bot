"""Conservative quantity normalization for comparing package unit prices."""
from dataclasses import dataclass
from decimal import Decimal
import re

from providers.base import Product


@dataclass(frozen=True)
class NormalizedQuantity:
    amount: Decimal
    unit: str


_QUANTITY_RE = re.compile(
    r"^\s*(\d+(?:[.,]\d+)?)\s*(кг|kg|г|гр|g|л|l|мл|ml|шт|штук|pcs)\s*$",
    re.IGNORECASE,
)

_UNIT_FACTORS = {
    "кг": (Decimal("1000"), "g"),
    "kg": (Decimal("1000"), "g"),
    "г": (Decimal("1"), "g"),
    "гр": (Decimal("1"), "g"),
    "g": (Decimal("1"), "g"),
    "л": (Decimal("1000"), "ml"),
    "l": (Decimal("1000"), "ml"),
    "мл": (Decimal("1"), "ml"),
    "ml": (Decimal("1"), "ml"),
    "шт": (Decimal("1"), "pcs"),
    "штук": (Decimal("1"), "pcs"),
    "pcs": (Decimal("1"), "pcs"),
}


def normalize_quantity(value: str | None) -> NormalizedQuantity | None:
    """Parse only simple explicit quantities; ambiguous strings stay incomparable."""
    if not value:
        return None
    match = _QUANTITY_RE.fullmatch(value)
    if not match:
        return None
    try:
        amount = Decimal(match.group(1).replace(",", "."))
    except Exception:
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    factor, dimension = _UNIT_FACTORS[match.group(2).lower()]
    return NormalizedQuantity(amount * factor, dimension)


def unit_price(product: Product) -> Decimal | None:
    """Return price per kg, litre or item; never guess missing package size."""
    quantity = normalize_quantity(product.quantity)
    if quantity is None:
        return None
    return product.price / quantity.amount


def compare_unit_prices(products: list[Product]) -> list[Product]:
    """Sort comparable package sizes first, grouped by measurement dimension."""
    parsed = [(product, normalize_quantity(product.quantity)) for product in products]
    return sorted(
        parsed,
        key=lambda item: (
            item[1] is None,
            item[1].unit if item[1] else "zzz",
            unit_price(item[0]) if item[1] else Decimal("0"),
            item[0].name.casefold(),
        ),
    ) and [item[0] for item in sorted(
        parsed,
        key=lambda item: (
            item[1] is None,
            item[1].unit if item[1] else "zzz",
            unit_price(item[0]) if item[1] else Decimal("0"),
            item[0].name.casefold(),
        ),
    )]
