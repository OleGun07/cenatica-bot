"""Price history analysis based on stored, address-scoped observations."""
from decimal import Decimal
from typing import Any


def compare_latest_prices(history: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Compare the two newest observations; history must be newest-first."""
    if len(history) < 2:
        return None

    latest, previous = history[0], history[1]
    if latest["currency"] != previous["currency"]:
        raise ValueError("cannot compare observations with different currencies")

    current_price = Decimal(latest["price"])
    previous_price = Decimal(previous["price"])
    difference = current_price - previous_price

    if difference < 0:
        direction = "down"
    elif difference > 0:
        direction = "up"
    else:
        direction = "unchanged"

    percent = None
    if previous_price > 0:
        percent = (difference / previous_price * Decimal("100")).quantize(
            Decimal("0.01")
        )

    return {
        "direction": direction,
        "previous_price": previous_price,
        "current_price": current_price,
        "difference": difference,
        "change_percent": percent,
        "currency": latest["currency"],
        "previous_observed_at": previous["observed_at"],
        "current_observed_at": latest["observed_at"],
    }
