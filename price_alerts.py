"""Price alert evaluation and Telegram delivery helpers."""
from decimal import Decimal, InvalidOperation


def target_price_reached(rule: dict, observation: dict) -> bool:
    """Match exact offer identity and require an in-stock price at/below target."""
    if not rule.get("provider") or not rule.get("external_id") or not rule.get("address"):
        return False
    if any(
        rule.get(key) != observation.get(key)
        for key in ("provider", "external_id", "address")
    ):
        return False
    if observation.get("availability") != "in_stock":
        return False
    try:
        price = Decimal(str(observation["price"]))
        target = Decimal(str(rule["target_price"]))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return False
    return price.is_finite() and target.is_finite() and target > 0 and price <= target


def queue_if_target_price_reached(database, telegram_id: int, rule: dict, observation: dict) -> int | None:
    """Queue an alert only after exact-match, availability and target checks."""
    if not target_price_reached(rule, observation):
        return None
    observation_id = observation.get("id")
    tracking_id = rule.get("id")
    if not isinstance(observation_id, int) or not isinstance(tracking_id, int):
        return None
    return database.queue_price_alert(telegram_id, tracking_id, observation_id)


async def deliver_pending_price_alerts(database, bot, telegram_id: int) -> int:
    """Send pending alerts; mark sent only after Telegram accepts the message.

    Failed sends remain pending and can be retried by the next worker cycle.
    """
    delivered = 0
    for alert in database.get_pending_price_alerts(telegram_id):
        text = (
            f"Цена достигла вашей цели: {alert['product_query']}\n"
            f"Магазин: {alert['provider']}\n"
            f"Адрес: {alert['address']}\n"
            f"Текущая цена: {alert['price']} {alert['currency']}\n"
            f"Ваша целевая цена: {alert['target_price']} {alert['currency']}"
        )
        try:
            await bot.send_message(chat_id=telegram_id, text=text)
        except Exception:
            # Keep the row pending. The next cycle will retry it.
            continue
        if database.mark_price_alert_sent(telegram_id, alert["delivery_id"]):
            delivered += 1
    return delivered
