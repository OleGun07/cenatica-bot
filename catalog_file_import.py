"""Import a retailer-provided catalog snapshot after permission is confirmed.

This module accepts a documented export file only. It does not collect data
from retailer websites, authenticate to retailer accounts, or bypass controls.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from providers.base import Product
from providers.perekrestok import PerekrestokPayloadError, parse_catalog


MAX_PRODUCTS_PER_FILE = 20_000
PROVIDER = "perekrestok"


class CatalogFileImportError(ValueError):
    """Raised when an uploaded catalog file is not safe to import."""


@dataclass(frozen=True)
class CatalogFileImportResult:
    provider: str
    address: str
    products_seen: int
    unique_products: int
    complete: bool
    observed_at: datetime
    source_name: str


def _normalized_address(value: str) -> str:
    return re.sub(r"\\s+", " ", value).strip().casefold()


def parse_catalog_file(
    payload: Any,
    *,
    expected_address: str,
) -> tuple[list[Product], bool, str, datetime]:
    """Validate a permission-confirmed JSON snapshot and normalize its offers.

    Required envelope fields:
      provider, address, observed_at, currency, price_unit, products,
      source_name, usage_permission_confirmed.
    Optional:
      complete_catalog, items_key, field_map.

    The file's address must match the uploader's already saved delivery address.
    """
    if not isinstance(payload, Mapping):
        raise CatalogFileImportError("Файл должен содержать JSON-объект.")

    if str(payload.get("provider", "")).strip().casefold() != PROVIDER:
        raise CatalogFileImportError("На первом этапе поддерживается только Перекрёсток.")

    if payload.get("usage_permission_confirmed") is not True:
        raise CatalogFileImportError(
            "Импорт остановлен: в файле не подтверждено разрешение на использование данных."
        )

    source_name = str(payload.get("source_name", "")).strip()
    if not source_name:
        raise CatalogFileImportError("В файле не указан источник выгрузки.")

    file_address = str(payload.get("address", "")).strip()
    if not expected_address.strip() or _normalized_address(file_address) != _normalized_address(expected_address):
        raise CatalogFileImportError(
            "Адрес выгрузки не совпадает с сохранённым адресом доставки администратора."
        )

    if str(payload.get("currency", "")).strip().upper() != "RUB":
        raise CatalogFileImportError("Для первого импорта должна быть явно указана валюта RUB.")

    price_unit = str(payload.get("price_unit", "")).strip().lower()
    if price_unit not in {"rubles", "kopecks"}:
        raise CatalogFileImportError("Укажите price_unit: rubles или kopecks.")

    raw_observed_at = payload.get("observed_at")
    if not isinstance(raw_observed_at, str) or not raw_observed_at.strip():
        raise CatalogFileImportError("В файле отсутствует время получения каталога.")
    try:
        observed_at = datetime.fromisoformat(raw_observed_at.strip().replace("Z", "+00:00"))
    except ValueError:
        raise CatalogFileImportError("Неверный формат observed_at.") from None
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise CatalogFileImportError("observed_at должен содержать часовой пояс.")
    observed_at = observed_at.astimezone(timezone.utc)

    raw_products = payload.get("products")
    if not isinstance(raw_products, list) or not raw_products:
        raise CatalogFileImportError("Выгрузка не содержит массива products.")
    if len(raw_products) > MAX_PRODUCTS_PER_FILE:
        raise CatalogFileImportError(
            f"В одном файле допускается не более {MAX_PRODUCTS_PER_FILE} товарных записей."
        )

    field_map = payload.get("field_map")
    if field_map is not None and (
        not isinstance(field_map, Mapping)
        or any(not isinstance(key, str) or not isinstance(value, str) for key, value in field_map.items())
    ):
        raise CatalogFileImportError("field_map должен содержать пары строковых имён полей.")

    items_key = str(payload.get("items_key", "products")).strip()
    if items_key != "products":
        # The imported envelope itself always uses products. A field map maps
        # individual source columns, not the top-level import contract.
        raise CatalogFileImportError("В конверте импорта массив товаров должен называться products.")

    try:
        products = parse_catalog(
            raw_products,
            address=expected_address.strip(),
            items_key="products",
            field_map=field_map,
            price_unit=price_unit,
            observed_at=observed_at,
        )
    except (PerekrestokPayloadError, TypeError, KeyError) as exc:
        raise CatalogFileImportError(f"Не удалось разобрать товарные записи: {exc}") from None

    unique: dict[str, Product] = {}
    for product in products:
        unique[product.external_id] = product
    products = list(unique.values())

    complete = payload.get("complete_catalog", False) is True
    return products, complete, source_name, observed_at


def import_catalog_file(
    payload: Any,
    *,
    expected_address: str,
    database,
) -> CatalogFileImportResult:
    """Persist validated offers and an explicit complete/partial sync record."""
    products, complete, source_name, observed_at = parse_catalog_file(
        payload, expected_address=expected_address
    )
    started_at = datetime.now(timezone.utc)
    run_id = database.start_catalog_sync(
        PROVIDER,
        expected_address.strip(),
        started_at.isoformat(),
        source_name=source_name,
    )
    saved = 0
    try:
        for product in products:
            if database.save_catalog_offer(product):
                saved += 1
    except Exception:
        database.finish_catalog_sync(
            run_id,
            finished_at=datetime.now(timezone.utc).isoformat(),
            pages_read=1,
            products_seen=len(products),
            unique_products=len(products),
            complete=False,
            stopped_reason="import_error",
        )
        raise

    database.finish_catalog_sync(
        run_id,
        finished_at=datetime.now(timezone.utc).isoformat(),
        pages_read=1,
        products_seen=len(products),
        unique_products=len(products),
        complete=complete,
        stopped_reason="complete_snapshot" if complete else "partial_snapshot",
    )
    return CatalogFileImportResult(
        provider=PROVIDER,
        address=expected_address.strip(),
        products_seen=len(products),
        unique_products=len(products),
        complete=complete,
        observed_at=observed_at,
        source_name=source_name,
    )
