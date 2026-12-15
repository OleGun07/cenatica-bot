"""Bridge persisted basket items, exact SKU mappings and provider offers."""
from decimal import Decimal, InvalidOperation

from basket import BasketItem, ProviderBasket, compare_basket
from catalog import Catalog
from database import Database
from providers.base import Product


async def compare_saved_basket(
    database: Database,
    catalog: Catalog,
    telegram_id: int,
    address: str,
) -> list[ProviderBasket]:
    """Compare a user's saved basket using only explicitly mapped provider SKUs.

    Basket product_key values must be canonical IDs. Manually entered free-text
    names remain unresolved until a trusted mapping or product-selection flow
    assigns a canonical ID.
    """
    stored_items = database.get_basket(telegram_id)
    if not stored_items:
        return []

    items: list[BasketItem] = []
    for row in stored_items:
        try:
            quantity = Decimal(row["quantity"])
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError("stored basket quantity is invalid") from exc
        items.append(BasketItem(row["product_key"], quantity))

    if not catalog.is_connected:
        return []

    products = await catalog.offers(address)
    mapped_offers: list[tuple[str, Product]] = []
    for product in products:
        canonical_id = database.resolve_product_identity(
            product.provider, product.external_id
        )
        if canonical_id is not None:
            mapped_offers.append((canonical_id, product))

    return compare_basket(items, mapped_offers, address)
