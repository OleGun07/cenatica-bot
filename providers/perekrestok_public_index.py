"""Parser for publicly indexed Perekrestok product cards.

Search-index snapshots are intentionally kept separate from address-scoped
delivery offers. A search result does not prove a price for a chosen address.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping
from urllib.parse import urlparse


class PublicIndexParseError(ValueError):
    pass


@dataclass(frozen=True)
class PublicIndexProduct:
    provider: str
    external_id: str
    name: str
    price: Decimal
    old_price: Decimal | None
    quantity: str | None
    availability: str | None
    discount_text: str | None
    source_url: str
    observed_at: datetime
    brand: str | None = None
    category_id: str | None = None
    category_name: str | None = None
    address_scoped: bool = False


def _price(value: Any, field: str) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value).replace(" ", "").replace(",", ".").replace("₽", ""))
    except InvalidOperation:
        raise PublicIndexParseError(f"Invalid {field}") from None
    if not result.is_finite() or result <= 0:
        raise PublicIndexParseError(f"Invalid {field}")
    return result.quantize(Decimal("0.01"))


def parse_public_index_snapshot(
    payload: Mapping[str, Any],
) -> list[PublicIndexProduct]:
    """Parse explicitly structured search-index data without inventing scope."""
    if not isinstance(payload, Mapping):
        raise PublicIndexParseError("Snapshot must be an object")
    source_url = str(payload.get("source_url", "")).strip()
    parsed_url = urlparse(source_url)
    if parsed_url.scheme != "https" or parsed_url.hostname not in {
        "www.perekrestok.ru", "perekrestok.ru"
    }:
        raise PublicIndexParseError("Only official HTTPS Perekrestok URLs are accepted")
    raw_time = payload.get("observed_at")
    if not isinstance(raw_time, str):
        raise PublicIndexParseError("observed_at is required")
    try:
        observed_at = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
    except ValueError:
        raise PublicIndexParseError("Invalid observed_at") from None
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise PublicIndexParseError("observed_at must include a timezone")
    observed_at = observed_at.astimezone(timezone.utc)

    raw_products = payload.get("products")
    if not isinstance(raw_products, list) or not raw_products:
        raise PublicIndexParseError("products must be a non-empty list")
    result: list[PublicIndexProduct] = []
    seen: set[str] = set()
    for item in raw_products:
        if not isinstance(item, Mapping):
            raise PublicIndexParseError("Each product must be an object")
        sku = str(item.get("id", "")).strip()
        name = str(item.get("name", "")).strip()
        price = _price(item.get("price"), "price")
        old_price = _price(item.get("old_price"), "old_price")
        if not sku or not name or price is None:
            raise PublicIndexParseError("Each product requires id, name and price")
        if sku in seen:
            continue
        seen.add(sku)
        result.append(PublicIndexProduct(
            provider="perekrestok",
            external_id=sku,
            name=name,
            price=price,
            old_price=old_price,
            quantity=str(item["quantity"]).strip() if item.get("quantity") else None,
            availability=str(item["availability"]).strip() if item.get("availability") else None,
            discount_text=str(item["discount_text"]).strip() if item.get("discount_text") else None,
            brand=str(item["brand"]).strip() if item.get("brand") else None,
            category_id=str(item["category_id"]).strip() if item.get("category_id") else None,
            category_name=str(item["category_name"]).strip() if item.get("category_name") else None,
            source_url=source_url,
            observed_at=observed_at,
        ))
    return result
