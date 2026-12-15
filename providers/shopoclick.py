"""Parser and query helpers for Shopoclick city-level price exports.

These records are reference prices by retail chain, not address-specific
delivery offers. They intentionally do not implement CatalogProvider.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any


class ShopoclickDataError(ValueError):
    """Raised when a Shopoclick export has an invalid or inconsistent shape."""


@dataclass(frozen=True)
class CityPrice:
    city: str
    product_id: str
    product_name: str
    brand: str | None
    category_id: int | None
    category_name: str | None
    pack_value: Decimal | None
    pack_unit: str | None
    product_url: str | None
    store_id: str
    chain: str
    price: Decimal
    unit_price: Decimal | None
    currency: str
    observed_on: date


@dataclass(frozen=True)
class ShopoclickExport:
    city: str
    generated_at: datetime
    attribution: str
    attribution_url: str
    currency: str
    prices: tuple[CityPrice, ...]


def _decimal(value: Any, field: str, *, optional: bool = False) -> Decimal | None:
    if value is None and optional:
        return None
    if isinstance(value, bool):
        raise ShopoclickDataError(f"{field} must be a number")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ShopoclickDataError(f"{field} must be a number") from None
    if not result.is_finite() or result < 0:
        raise ShopoclickDataError(f"{field} must be finite and non-negative")
    return result


def parse_export(data: dict[str, Any]) -> ShopoclickExport:
    """Parse the published JSON structure and join price rows to products/stores."""
    if not isinstance(data, dict):
        raise ShopoclickDataError("export must be a JSON object")

    try:
        city = str(data["city"]).strip()
        generated_at = datetime.fromisoformat(
            str(data["generated_at"]).replace("Z", "+00:00")
        )
        attribution = str(data["attribution"]).strip()
        attribution_url = str(data["attribution_url"]).strip()
        currency = str(data["currency"]).strip()
        products = data["products"]
        stores = data["stores"]
        categories = data.get("categories", [])
        price_rows = data["prices"]
    except (KeyError, TypeError, ValueError):
        raise ShopoclickDataError("missing or invalid export metadata/sections") from None

    if not city or not attribution or not attribution_url:
        raise ShopoclickDataError("city and attribution fields must not be empty")
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ShopoclickDataError("generated_at must include a timezone")
    if len(currency) != 3 or not currency.isalpha():
        raise ShopoclickDataError("currency must be a three-letter code")

    def index_rows(rows: Any, label: str) -> dict[str, dict[str, Any]]:
        if not isinstance(rows, list):
            raise ShopoclickDataError(f"{label} must be an array")
        indexed = {}
        for row in rows:
            if not isinstance(row, dict) or "id" not in row:
                raise ShopoclickDataError(f"invalid {label} entry")
            key = str(row["id"])
            if key in indexed:
                raise ShopoclickDataError(f"duplicate {label} id: {key}")
            indexed[key] = row
        return indexed

    product_map = index_rows(products, "products")
    store_map = index_rows(stores, "stores")
    category_map = index_rows(categories, "categories")

    if not isinstance(price_rows, list):
        raise ShopoclickDataError("prices must be an array")

    # Keep the latest dated observation for each product/store pair.
    latest: dict[tuple[str, str], CityPrice] = {}
    for row in price_rows:
        if not isinstance(row, dict):
            raise ShopoclickDataError("invalid prices entry")
        try:
            product_id = str(row["product_id"])
            store_id = str(row["store_id"])
            product = product_map[product_id]
            store = store_map[store_id]
            observed_on = date.fromisoformat(str(row["date"]))
            price = _decimal(row["price"], "price")
            unit_price = _decimal(row.get("unit_price"), "unit_price", optional=True)
        except KeyError as exc:
            raise ShopoclickDataError(f"price row references missing data: {exc}") from None
        except (TypeError, ValueError):
            raise ShopoclickDataError("invalid price row") from None

        if price is None:
            raise ShopoclickDataError("price is required")
        category_id = product.get("category_id")
        category = category_map.get(str(category_id)) if category_id is not None else None
        pack_value = _decimal(
            product.get("pack_value"), "pack_value", optional=True
        )
        item = CityPrice(
            city=city,
            product_id=product_id,
            product_name=str(product.get("name", "")).strip(),
            brand=product.get("brand"),
            category_id=int(category_id) if category_id is not None else None,
            category_name=category.get("name") if category else None,
            pack_value=pack_value,
            pack_unit=product.get("pack_unit"),
            product_url=product.get("url"),
            store_id=store_id,
            chain=str(store.get("chain", "")).strip(),
            price=price,
            unit_price=unit_price,
            currency=currency,
            observed_on=observed_on,
        )
        if not item.product_name or not item.chain:
            raise ShopoclickDataError("product name and store chain are required")
        key = (product_id, store_id)
        if key not in latest or item.observed_on > latest[key].observed_on:
            latest[key] = item

    return ShopoclickExport(
        city=city,
        generated_at=generated_at,
        attribution=attribution,
        attribution_url=attribution_url,
        currency=currency,
        prices=tuple(latest.values()),
    )


def search_city_prices(
    export: ShopoclickExport,
    query: str = "",
    *,
    chain: str | None = None,
    category_id: int | None = None,
    limit: int = 50,
) -> list[CityPrice]:
    """Search city reference prices; no stock or delivery availability is implied."""
    if limit < 1:
        raise ValueError("limit must be positive")
    needle = query.strip().casefold()
    chain_filter = chain.strip().casefold() if chain else None
    results = [
        item for item in export.prices
        if (not needle or needle in item.product_name.casefold()
            or (item.brand and needle in item.brand.casefold()))
        and (chain_filter is None or item.chain.casefold() == chain_filter)
        and (category_id is None or item.category_id == category_id)
    ]
    return sorted(
        results,
        key=lambda item: (item.price, item.product_name.casefold(), item.chain.casefold()),
    )[:limit]
