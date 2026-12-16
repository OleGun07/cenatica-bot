"""Catalog orchestration and safe ranking of verified offers."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from providers.base import Availability, CatalogProvider, DiscountKind, Product


MAX_OFFER_AGE = timedelta(hours=24)

RESTRICTED_DISCOUNTS = {
    DiscountKind.COUPON,
    DiscountKind.LOYALTY,
    DiscountKind.PERSONAL,
    DiscountKind.NEW_CUSTOMER,
}


def savings_amount(product: Product) -> Decimal | None:
    """Return savings only for an explicitly classified public sale."""
    if product.discount_kind not in {DiscountKind.SALE, DiscountKind.MULTIBUY}:
        return None
    if product.old_price is None or product.old_price <= product.price:
        return None
    return product.old_price - product.price


def is_fresh(
    product: Product,
    *,
    now: datetime | None = None,
    max_age: timedelta = MAX_OFFER_AGE,
) -> bool:
    """Reject offers older than the freshness window or dated in the future."""
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must include a timezone")
    if max_age < timedelta(0):
        raise ValueError("max_age must not be negative")
    age = current_time - product.observed_at
    return timedelta(0) <= age <= max_age


def is_comparable(
    product: Product,
    address: str,
    *,
    include_restricted: bool = False,
    now: datetime | None = None,
    max_age: timedelta = MAX_OFFER_AGE,
) -> bool:
    """Only rank fresh, confirmed in-stock offers valid for the requested address."""
    if not is_fresh(product, now=now, max_age=max_age):
        return False
    if product.availability != Availability.IN_STOCK:
        return False
    requested_address = address.strip().casefold()
    offer_address = product.address.strip().casefold() if product.address else ""
    if not requested_address or not offer_address or offer_address != requested_address:
        return False
    if not include_restricted and product.discount_kind in RESTRICTED_DISCOUNTS:
        return False
    return True


def best_prices(products: list[Product], address: str) -> list[Product]:
    """Rank verified, address-matching offers by current price."""
    eligible = [p for p in products if is_comparable(p, address)]
    return sorted(eligible, key=lambda p: (p.price, p.name.casefold(), p.provider.casefold()))


def best_discounts(products: list[Product], address: str) -> list[Product]:
    """Rank explicitly classified public sales by absolute savings, then percentage."""
    eligible = [
        p for p in products
        if p.discount_kind in {DiscountKind.SALE, DiscountKind.MULTIBUY}
        and (
            p.discount_kind != DiscountKind.MULTIBUY
            or bool(p.discount_eligibility and p.discount_eligibility.strip())
        )
        and is_comparable(p, address)
        and savings_amount(p) is not None
    ]
    return sorted(
        eligible,
        key=lambda p: (
            savings_amount(p) or Decimal("0"),
            p.discount_percent or 0,
        ),
        reverse=True,
    )


class Catalog:
    def __init__(self, providers: list[CatalogProvider] | None = None):
        self.providers = providers or []

    @property
    def is_connected(self) -> bool:
        return bool(self.providers)

    async def _collect(
        self, query: str, address: str, category_id: str | None = None
    ) -> list[Product]:
        results: list[Product] = []
        for provider in self.providers:
            if category_id is None:
                results.extend(await provider.search(query, address))
            else:
                results.extend(await provider.search(query, address, category_id))
        return results

    def categories(self, address: str) -> list[dict]:
        """Return categories supplied by providers for the exact delivery address."""
        categories: dict[str, dict] = {}
        for provider in self.providers:
            list_categories = getattr(provider, "categories", None)
            if list_categories is None:
                continue
            for item in list_categories(address):
                category_id = item.get("category_id")
                if not category_id:
                    continue
                if category_id not in categories:
                    categories[category_id] = dict(item)
                else:
                    categories[category_id]["product_count"] += item.get("product_count", 0)
        return sorted(categories.values(), key=lambda item: item["category_name"].casefold())

    async def search(
        self, query: str, address: str, category_id: str | None = None
    ) -> list[Product]:
        """Search returns only offers confirmed in stock for this address."""
        products = await self._collect(query, address, category_id)
        return best_prices(products, address)

    async def search_category(self, category_id: str, address: str) -> list[Product]:
        if not category_id.strip():
            raise ValueError("category_id is required")
        products = await self._collect("", address, category_id.strip())
        return best_prices(products, address)

    async def offers(self, address: str) -> list[Product]:
        """Collect all verified in-stock offers for an address."""
        products = await self._collect("", address)
        return best_prices(products, address)

    async def best_prices(self, address: str) -> list[Product]:
        return best_prices(await self._collect("", address), address)

    async def best_discounts(self, address: str) -> list[Product]:
        return best_discounts(await self._collect("", address), address)
