"""Bridge verified catalog offers to price history and alert queue."""
from price_alerts import queue_if_target_price_reached


def record_offers_and_queue_alerts(database, products: list) -> int:
    """Persist offers and queue alerts for exact active rules.

    The caller must pass offers already validated for freshness, availability,
    and the user's delivery address by the catalog layer.
    Returns the number of newly queued notifications.
    """
    queued = 0
    for product in products:
        if not product.address:
            continue
        database.record_price_observation(product)
        observation_id = database.get_price_observation_id(product)
        if observation_id is None:
            continue
        observation = {
            "id": observation_id,
            "provider": product.provider,
            "external_id": product.external_id,
            "address": product.address,
            "price": product.price,
            "availability": product.availability.value,
        }
        for rule in database.get_verified_price_tracking_for_offer(
            product.provider, product.external_id, product.address
        ):
            delivery_id = queue_if_target_price_reached(
                database, rule["telegram_id"], rule, observation
            )
            if delivery_id is not None:
                queued += 1
    return queued
