"""Safe target-price checks against exact, address-scoped observations."""
from decimal import Decimal
from typing import Any


def target_price_reached(rule: dict[str, Any], observation: dict[str, Any]) -> bool:
    """Return True only for a matching SKU/address that is confirmed in stock."""
    required = ("provider", "external_id", "address", "target_price")
    if any(rule.get(key) in (None, "") for key in required):
        return False

    if (
        observation.get("provider") != rule["provider"]
        or observation.get("external_id") != rule["external_id"]
        or observation.get("address") != rule["address"]
        or observation.get("availability") != "in_stock"
    ):
        return False

    target = Decimal(str(rule["target_price"]))
    price = Decimal(str(observation["price"]))
    if not target.is_finite() or target <= 0 or not price.is_finite():
        return False
    return price <= target
