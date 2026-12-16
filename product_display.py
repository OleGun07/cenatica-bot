"""Consistent Telegram presentation for verified catalog offers."""
from decimal import Decimal

from catalog import savings_amount
from product_comparison import normalize_quantity, unit_price
from providers.base import DiscountKind, Product


_CURRENCY_SYMBOLS = {
    "RUB": "₽",
    "EUR": "€",
    "USD": "$",
}

_PROVIDER_LABELS = {
    "perekrestok": "Перекрёсток",
    "samokat": "Самокат",
    "yandex_lavka": "Яндекс Лавка",
    "ozon_fresh": "Ozon Fresh",
}


def money(value: Decimal, currency: str) -> str:
    symbol = _CURRENCY_SYMBOLS.get(currency, currency)
    return f"{value:.2f} {symbol}"


def unit_price_text(product: Product) -> str | None:
    quantity = normalize_quantity(product.quantity)
    amount = unit_price(product)
    if quantity is None or amount is None:
        return None
    labels = {"g": "кг", "ml": "л", "pcs": "шт."}
    label = labels.get(quantity.unit)
    return f"{money(amount, product.currency)}/{label}" if label else None


def format_offer(
    product: Product,
    index: int,
    *,
    show_discount: bool = False,
) -> str:
    """Format product details without inferring an unverified discount."""
    lines = [f"{index}. {product.name}"]
    if product.brand and product.brand.casefold() not in product.name.casefold():
        lines.append(f"Бренд: {product.brand}")
    if product.quantity:
        lines.append(f"Фасовка: {product.quantity}")

    price_line = f"Цена: {money(product.price, product.currency)}"
    if product.old_price is not None and product.old_price > product.price:
        price_line += f" · старая цена {money(product.old_price, product.currency)}"
    lines.append(price_line)

    if product.discount_eligibility:
        lines.append(f"Условие предложения: {product.discount_eligibility}")

    if show_discount:
        saved = savings_amount(product)
        if saved is not None and product.discount_kind == DiscountKind.SALE:
            percent = product.discount_percent
            percent_text = f" ({percent}%)" if percent is not None else ""
            lines.append(
                f"Публичная скидка{percent_text}: экономия "
                f"{money(saved, product.currency)}"
            )
        elif (
            saved is not None
            and product.discount_kind == DiscountKind.MULTIBUY
            and product.discount_eligibility
        ):
            percent = product.discount_percent
            percent_text = f" ({percent}%)" if percent is not None else ""
            lines.append(
                f"Многотоварная скидка{percent_text}: экономия "
                f"{money(saved, product.currency)} за единицу"
            )

    unit_line = unit_price_text(product)
    if unit_line:
        lines.append(f"Цена за единицу: {unit_line}")

    provider_label = _PROVIDER_LABELS.get(product.provider.casefold(), product.provider)
    lines.append(f"Магазин: {provider_label}")
    return "\n".join(lines)
