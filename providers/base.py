"""Interfaces and canonical offer model for catalog providers."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
import re
from typing import Protocol


class Availability(StrEnum):
    IN_STOCK = "in_stock"
    OUT_OF_STOCK = "out_of_stock"
    UNKNOWN = "unknown"


class DiscountKind(StrEnum):
    NONE = "none"
    SALE = "sale"
    MULTIBUY = "multibuy"
    COUPON = "coupon"
    LOYALTY = "loyalty"
    PERSONAL = "personal"
    NEW_CUSTOMER = "new_customer"


@dataclass(frozen=True)
class Product:
    """A provider's offer for one product in a particular delivery context.

    Prices use Decimal to avoid binary floating-point rounding. Product identity
    is kept separate from offer context such as price, stock and address.
    """

    provider: str
    external_id: str
    name: str
    price: Decimal
    old_price: Decimal | None = None
    currency: str = "RUB"
    quantity: str | None = None
    product_url: str | None = None
    availability: Availability = Availability.UNKNOWN
    address: str | None = None
    observed_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    discount_kind: DiscountKind = DiscountKind.NONE
    discount_eligibility: str | None = None
    brand: str | None = None
    category_id: str | None = None
    category_name: str | None = None

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ValueError("provider must not be empty")
        if not self.external_id.strip():
            raise ValueError("external_id must not be empty")
        if not self.name.strip():
            raise ValueError("name must not be empty")
        if not isinstance(self.price, Decimal):
            raise TypeError("price must be Decimal")
        if not self.price.is_finite() or self.price < 0:
            raise ValueError("price must be a finite non-negative amount")
        if self.old_price is not None:
            if not isinstance(self.old_price, Decimal):
                raise TypeError("old_price must be Decimal")
            if not self.old_price.is_finite() or self.old_price <= 0:
                raise ValueError("old_price must be a finite positive amount")
        if not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("currency must be a three-letter uppercase code")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")

    @property
    def discount_percent(self) -> int | None:
        if self.old_price is None or self.old_price <= self.price:
            return None
        return round((1 - self.price / self.old_price) * 100)


class CatalogProvider(Protocol):
    name: str

    async def search(
        self, query: str, address: str, category_id: str | None = None
    ) -> list[Product]:
        """Return verified offers available for the supplied address and category."""
        ...
