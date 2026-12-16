"""Pure parser for explicitly mapped Perekrestok catalog payloads.

This module performs no network requests and does not handle cookies, tokens,
CAPTCHA or browser sessions. Field names are supplied by the caller because
the retailer's live payload contract has not been validated.
"""
from collections.abc import Mapping
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from providers.base import Availability, DiscountKind, Product


class PerekrestokPayloadError(ValueError):
    """Raised when a payload cannot be safely normalized."""


def _required_text(item: Mapping[str, Any], key: str) -> str:
    value = item.get(key)
    if value is None or not str(value).strip():
        raise PerekrestokPayloadError(f"missing required field: {key}")
    return str(value).strip()


def _price(value: Any, *, unit: str) -> Decimal:
    """Parse a price using an explicit unit: 'rubles' or 'kopecks'."""
    if unit not in {"rubles", "kopecks"}:
        raise PerekrestokPayloadError("price unit must be 'rubles' or 'kopecks'")
    try:
        amount = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        raise PerekrestokPayloadError("invalid price value") from None
    if not amount.is_finite() or amount < 0:
        raise PerekrestokPayloadError("price must be finite and non-negative")
    return amount / Decimal("100") if unit == "kopecks" else amount


def _optional_price(item: Mapping[str, Any], key: str, unit: str) -> Decimal | None:
    value = item.get(key)
    return None if value in (None, "") else _price(value, unit=unit)


def _availability(value: Any) -> Availability:
    normalized = str(value or "").strip().lower()
    mapping = {
        "in_stock": Availability.IN_STOCK,
        "available": Availability.IN_STOCK,
        "true": Availability.IN_STOCK,
        "out_of_stock": Availability.OUT_OF_STOCK,
        "unavailable": Availability.OUT_OF_STOCK,
        "false": Availability.OUT_OF_STOCK,
    }
    return mapping.get(normalized, Availability.UNKNOWN)


def parse_product(
    item: Mapping[str, Any],
    *,
    address: str,
    observed_at: datetime | None = None,
    field_map: Mapping[str, str] | None = None,
    price_unit: str = "rubles",
) -> Product:
    """Normalize one item using caller-supplied payload field names.

    Required field_map keys: id, name, price. Optional: old_price, quantity,
    url, availability, discount_kind, discount_eligibility, brand, category_id,
    category_name.
    """
    fields = {
        "id": "id",
        "name": "name",
        "price": "price",
        "old_price": "old_price",
        "quantity": "quantity",
        "url": "url",
        "availability": "availability",
        "discount_kind": "discount_kind",
        "discount_eligibility": "discount_eligibility",
        "brand": "brand",
        "category_id": "category_id",
        "category_name": "category_name",
    }
    if field_map:
        fields.update(field_map)

    for required in ("id", "name", "price"):
        if not fields.get(required):
            raise PerekrestokPayloadError(f"field mapping is missing: {required}")

    old_price = _optional_price(item, fields["old_price"], price_unit)
    raw_kind = item.get(fields["discount_kind"])
    normalized_kind = str(raw_kind or "").strip().casefold().replace("-", "_")
    if normalized_kind in {"multi_buy", "buy_more_save_more"}:
        normalized_kind = DiscountKind.MULTIBUY.value
    try:
        kind = DiscountKind(normalized_kind) if normalized_kind else DiscountKind.NONE
    except ValueError:
        kind = DiscountKind.NONE

    if not address.strip():
        raise PerekrestokPayloadError("address must not be empty for an address-based offer")

    timestamp = observed_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise PerekrestokPayloadError("observed_at must be timezone-aware")

    return Product(
        provider="perekrestok",
        external_id=_required_text(item, fields["id"]),
        name=_required_text(item, fields["name"]),
        price=_price(item.get(fields["price"]), unit=price_unit),
        old_price=old_price,
        quantity=(str(item[fields["quantity"]]).strip()
                  if item.get(fields["quantity"]) not in (None, "") else None),
        product_url=(str(item[fields["url"]]).strip()
                     if item.get(fields["url"]) not in (None, "") else None),
        availability=_availability(item.get(fields["availability"])),
        address=address.strip() or None,
        observed_at=timestamp,
        discount_kind=kind,
        discount_eligibility=(
            str(item[fields["discount_eligibility"]]).strip()
            if item.get(fields["discount_eligibility"]) not in (None, "") else None
        ),
        brand=(
            str(item[fields["brand"]]).strip()
            if item.get(fields["brand"]) not in (None, "") else None
        ),
        category_id=(
            str(item[fields["category_id"]]).strip()
            if item.get(fields["category_id"]) not in (None, "") else None
        ),
        category_name=(
            str(item[fields["category_name"]]).strip()
            if item.get(fields["category_name"]) not in (None, "") else None
        ),
    )


def parse_catalog(
    payload: Any,
    *,
    address: str,
    items_key: str,
    field_map: Mapping[str, str] | None = None,
    price_unit: str = "rubles",
    observed_at: datetime | None = None,
) -> list[Product]:
    """Parse a list or a mapped list inside a response object."""
    if isinstance(payload, Mapping):
        items = payload.get(items_key)
    else:
        items = payload
    if not isinstance(items, list):
        raise PerekrestokPayloadError(f"catalog items must be a list at {items_key!r}")
    products: list[Product] = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise PerekrestokPayloadError(
                f"catalog item at index {index} must be an object"
            )
        products.append(
            parse_product(
                item,
                address=address,
                observed_at=observed_at,
                field_map=field_map,
                price_unit=price_unit,
            )
        )
    return products
