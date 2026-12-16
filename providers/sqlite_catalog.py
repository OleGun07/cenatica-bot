"""Read verified, address-scoped offers from the local SQLite catalog."""
from datetime import datetime
from decimal import Decimal

from database import Database
from providers.base import Availability, DiscountKind, Product


class SQLiteCatalogProvider:
    name = "sqlite"

    def __init__(self, database: Database, *, provider: str | None = None):
        self.database = database
        self.provider = provider

    async def search(
        self, query: str, address: str, category_id: str | None = None
    ) -> list[Product]:
        rows = self.database.search_address_offers(
            address, query=query, provider=self.provider,
            category_id=category_id, limit=500
        )
        products = []
        for row in rows:
            try:
                observed_at = datetime.fromisoformat(row["observed_at"])
                products.append(
                    Product(
                        provider=row["provider"],
                        external_id=row["external_id"],
                        name=row["name"],
                        price=Decimal(row["price"]),
                        old_price=(
                            Decimal(row["old_price"])
                            if row["old_price"] is not None else None
                        ),
                        currency=row["currency"],
                        quantity=row["quantity"],
                        product_url=row["product_url"],
                        availability=Availability(row["availability"]),
                        address=row["address"],
                        observed_at=observed_at,
                        discount_kind=DiscountKind(row["discount_kind"]),
                        discount_eligibility=row["discount_eligibility"],
                        brand=row["brand"],
                        category_id=row["category_id"],
                        category_name=row["category_name"],
                    )
                )
            except (ValueError, TypeError, KeyError):
                # Ignore malformed legacy rows; never present them as verified offers.
                continue
        return products

    def categories(self, address: str) -> list[dict]:
        return self.database.list_address_categories(
            address, provider=self.provider
        )
