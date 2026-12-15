"""Freshness rules for city-level reference prices.

These helpers are deliberately separate from address-specific catalog freshness:
Shopoclick observations are dated by calendar day and may be updated weekly.
"""
from datetime import date, timedelta

from providers.shopoclick import CityPrice


DEFAULT_CITY_PRICE_MAX_AGE = timedelta(days=8)


def is_city_price_fresh(
    item: CityPrice,
    *,
    today: date | None = None,
    max_age: timedelta = DEFAULT_CITY_PRICE_MAX_AGE,
) -> bool:
    """Return whether a city price observation is within its freshness window."""
    current_day = today or date.today()
    if max_age < timedelta(0):
        raise ValueError("max_age must not be negative")
    age = current_day - item.observed_on
    return timedelta(0) <= age <= max_age


def filter_fresh_city_prices(
    items: list[CityPrice],
    *,
    today: date | None = None,
    max_age: timedelta = DEFAULT_CITY_PRICE_MAX_AGE,
) -> list[CityPrice]:
    """Keep only dated city-price observations within the requested age window."""
    return [
        item for item in items
        if is_city_price_fresh(item, today=today, max_age=max_age)
    ]
