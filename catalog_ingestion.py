"""Address-scoped, paginated catalog ingestion primitives.

This module deliberately contains no retailer networking or scraping logic.
A provider adapter may supply pages only through an authorized data source.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Awaitable, Callable, Protocol, Sequence

from providers.base import Product


@dataclass(frozen=True)
class CatalogPage:
    """One page of a retailer catalog.

    next_cursor=None is the only signal that the provider has reached the end.
    An empty page with a cursor is not treated as a complete catalog.
    """

    products: Sequence[Product]
    next_cursor: str | None


class CatalogPageSource(Protocol):
    async def fetch_catalog_page(
        self, address: str, cursor: str | None
    ) -> CatalogPage:
        """Fetch one page for the exact delivery address."""
        ...


@dataclass(frozen=True)
class CatalogIngestionResult:
    address: str
    products_seen: int
    unique_products: int
    pages_read: int
    complete: bool
    stopped_reason: str
    started_at: datetime
    finished_at: datetime


async def ingest_full_catalog(
    source: CatalogPageSource,
    address: str,
    save_product: Callable[[Product], Awaitable[None] | None],
    *,
    max_pages: int = 1000,
) -> CatalogIngestionResult:
    """Read every page until the source signals completion or a safety limit hits.

    Repeated cursors are rejected to prevent infinite loops. Products for another
    address are rejected instead of silently entering this address's catalog.
    The caller controls persistence; only successfully processed products count.
    """
    address = address.strip()
    if not address:
        raise ValueError("address must not be empty")
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")

    started_at = datetime.now(timezone.utc)
    cursor: str | None = None
    seen_cursors: set[str] = set()
    seen_products: set[tuple[str, str]] = set()
    products_seen = 0
    pages_read = 0
    complete = False
    stopped_reason = "page_limit_reached"

    while pages_read < max_pages:
        page = await source.fetch_catalog_page(address, cursor)
        if not isinstance(page, CatalogPage):
            raise TypeError("provider must return CatalogPage")
        pages_read += 1

        for product in page.products:
            if not isinstance(product, Product):
                raise TypeError("catalog page contains a non-Product item")
            if not product.address or product.address.strip().casefold() != address.casefold():
                raise ValueError(
                    f"product {product.provider}:{product.external_id} "
                    "does not match the requested delivery address"
                )
            key = (product.provider, product.external_id)
            if key in seen_products:
                continue
            result = save_product(product)
            if hasattr(result, "__await__"):
                await result
            seen_products.add(key)
            products_seen += 1

        if page.next_cursor is None:
            complete = True
            stopped_reason = "end_of_catalog"
            break

        next_cursor = str(page.next_cursor).strip()
        if not next_cursor:
            raise ValueError("next_cursor must be non-empty or None")
        if next_cursor in seen_cursors or next_cursor == cursor:
            stopped_reason = "repeated_cursor"
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    return CatalogIngestionResult(
        address=address,
        products_seen=products_seen,
        unique_products=len(seen_products),
        pages_read=pages_read,
        complete=complete,
        stopped_reason=stopped_reason,
        started_at=started_at,
        finished_at=datetime.now(timezone.utc),
    )

async def sync_full_catalog(
    source: CatalogPageSource,
    database,
    provider: str,
    address: str,
    *,
    max_pages: int = 1000,
) -> CatalogIngestionResult:
    """Run a catalog import and persist its completion status."""
    provider = provider.strip()
    address = address.strip()
    if not provider or not address:
        raise ValueError("provider and address are required")

    run_id = database.start_catalog_sync(
        provider, address, datetime.now(timezone.utc).isoformat()
    )

    def save_provider_product(product: Product) -> None:
        if product.provider != provider:
            raise ValueError(
                f"expected provider {provider}, received {product.provider}"
            )
        database.save_catalog_offer(product)

    try:
        result = await ingest_full_catalog(
            source, address, save_provider_product, max_pages=max_pages
        )
    except Exception:
        database.finish_catalog_sync(
            run_id,
            finished_at=datetime.now(timezone.utc).isoformat(),
            pages_read=0,
            products_seen=0,
            unique_products=0,
            complete=False,
            stopped_reason="error",
        )
        raise

    database.finish_catalog_sync(
        run_id,
        finished_at=result.finished_at.isoformat(),
        pages_read=result.pages_read,
        products_seen=result.products_seen,
        unique_products=result.unique_products,
        complete=result.complete,
        stopped_reason=result.stopped_reason,
    )
    return result

