"""Cenatica Telegram bot and HTTP webhook entry point."""
import asyncio
import logging
import os

import aiohttp

from aiohttp import web
from telegram import Update
from telegram.ext import Application

from catalog import Catalog
from config import Settings
from database import Database
from providers.sqlite_catalog import SQLiteCatalogProvider
from handlers import keyboard, setup_handlers
from seed_public_promotions import load_seed_public_promotions
from price_alerts import deliver_pending_price_alerts
from webapp_security import validate_telegram_init_data

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("cenatica")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def run() -> None:
    settings = Settings.from_env()
    database = Database(settings.database_path)
    database.initialize()
    seeded = load_seed_public_promotions(database)
    logger.info("Loaded %s bundled public promotion records", seeded)
    catalog = Catalog([SQLiteCatalogProvider(database)])

    telegram_app = Application.builder().token(settings.bot_token).build()
    setup_handlers(
        telegram_app,
        database,
        catalog,
        settings.base_url,
        settings.catalog_import_admin_ids,
    )

    runner = web.AppRunner(_build_web_app(telegram_app, settings.webhook_secret, database))
    app_initialized = False
    app_started = False
    runner_setup = False
    webhook_set = False
    alert_worker = None

    try:
        await telegram_app.initialize()
        app_initialized = True

        await telegram_app.start()
        app_started = True
        alert_worker = asyncio.create_task(
            _price_alert_delivery_loop(database, telegram_app.bot),
            name="price-alert-delivery",
        )

        await runner.setup()
        runner_setup = True
        site = web.TCPSite(runner, host="0.0.0.0", port=settings.port)
        await site.start()

        await telegram_app.bot.set_webhook(
            url=f"{settings.base_url}/telegram",
            secret_token=settings.webhook_secret,
            drop_pending_updates=True,
        )
        webhook_set = True
        logger.info("Cenatica started on port %s", settings.port)

        await asyncio.Event().wait()
    finally:
        # Cleanup each successfully initialized resource even if a later startup
        # step fails. One cleanup error must not prevent the remaining steps.
        if alert_worker is not None:
            alert_worker.cancel()
            try:
                await alert_worker
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Price alert worker stopped with an error")
        if webhook_set:
            try:
                await telegram_app.bot.delete_webhook()
            except Exception:
                logger.exception("Failed to delete Telegram webhook during shutdown")
        if runner_setup:
            try:
                await runner.cleanup()
            except Exception:
                logger.exception("Failed to clean up HTTP server")
        if app_started:
            try:
                await telegram_app.stop()
            except Exception:
                logger.exception("Failed to stop Telegram application")
        if app_initialized:
            try:
                await telegram_app.shutdown()
            except Exception:
                logger.exception("Failed to shut down Telegram application")


async def _price_alert_delivery_loop(database: Database, bot, interval: int = 60) -> None:
    """Retry pending Telegram notifications periodically without blocking updates."""
    while True:
        try:
            for telegram_id in database.get_price_alert_user_ids():
                await deliver_pending_price_alerts(database, bot, telegram_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Price alert delivery cycle failed")
        await asyncio.sleep(interval)


def _build_web_app(telegram_app: Application, webhook_secret: str, database: Database) -> web.Application:
    web_app = web.Application()
    geocode_lock = asyncio.Lock()
    last_geocode_request = 0.0
    webhook_path = "/telegram"

    async def health(_request: web.Request) -> web.Response:
        return web.json_response({"status": "ok", "service": "cenatica-bot"})

    def format_delivery_address(item: dict) -> str:
        """Return only locality, street and house number for delivery address UI."""
        parts = item.get("address") or {}
        locality = (
            parts.get("city") or parts.get("town") or parts.get("village")
            or parts.get("municipality") or parts.get("city_district")
        )
        street = (
            parts.get("road") or parts.get("pedestrian")
            or parts.get("residential") or parts.get("street")
        )
        house = parts.get("house_number")
        if not (locality and street):
            return ""
        return f"{locality}, {street}, {house}" if house else f"{locality}, {street}"

    async def suggest_address(request: web.Request) -> web.Response:
        query = request.query.get("q", "").strip()
        if len(query) < 3 or len(query) > 120:
            raise web.HTTPBadRequest(text="Invalid suggestion query")
        api_key = os.getenv("DADATA_API_KEY", "").strip()
        if not api_key:
            logger.error("DADATA_API_KEY is not configured")
            raise web.HTTPServiceUnavailable(text="Address suggestions are not configured")
        timeout = aiohttp.ClientTimeout(total=7)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address",
                    json={"query": query, "count": 5, "language": "ru", "locations": [{"country": "Россия"}]},
                    headers={
                        "Authorization": f"Token {api_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                ) as response:
                    if response.status != 200:
                        logger.warning("DaData suggestions returned HTTP %s", response.status)
                        raise web.HTTPBadGateway(text="Address suggestions are temporarily unavailable")
                    payload = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            logger.warning("DaData address suggestion request failed")
            raise web.HTTPBadGateway(text="Address suggestions are temporarily unavailable") from None

        suggestions = []
        seen = set()
        for item in payload.get("suggestions", []):
            data = item.get("data") or {}
            locality = data.get("city") or data.get("settlement") or data.get("region")
            street = data.get("street")
            house = data.get("house")
            if not (locality and street):
                continue
            street_type = data.get("street_type_full") or data.get("street_type") or ""
            street_label = f"{street_type} {street}".strip()
            house_label = ""
            if house:
                house_type = data.get("house_type_full") or data.get("house_type") or "дом"
                house_label = f", {house_type} {house}"
            label = f"{locality}, {street_label}{house_label}"
            key = label.casefold()
            unrestricted_value = item.get("unrestricted_value") or item.get("value")
            if not unrestricted_value or key in seen:
                continue
            seen.add(key)
            suggestions.append({
                "display_name": label,
                "unrestricted_value": unrestricted_value,
            })
            if len(suggestions) >= 5:
                break
        return web.json_response(suggestions)

    async def select_address(request: web.Request) -> web.Response:
        nonlocal last_geocode_request
        api_key = os.getenv("DADATA_API_KEY", "").strip()
        if not api_key:
            raise web.HTTPServiceUnavailable(text="Address selection is not configured")
        try:
            payload = await request.json()
            unrestricted_value = str(payload.get("unrestricted_value", "")).strip()
        except (ValueError, TypeError, AttributeError):
            raise web.HTTPBadRequest(text="Invalid selected address") from None
        if not unrestricted_value or len(unrestricted_value) > 300:
            raise web.HTTPBadRequest(text="Invalid selected address")

        timeout = aiohttp.ClientTimeout(total=7)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address",
                    json={"query": unrestricted_value, "count": 1, "language": "ru"},
                    headers={
                        "Authorization": f"Token {api_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                ) as response:
                    if response.status != 200:
                        logger.warning("DaData selected-address lookup returned HTTP %s", response.status)
                        raise web.HTTPBadGateway(text="Could not verify the selected address")
                    result = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            logger.warning("DaData selected-address lookup failed")
            raise web.HTTPBadGateway(text="Could not verify the selected address") from None

        items = result.get("suggestions") or []
        if not items:
            raise web.HTTPNotFound(text="Selected address was not found")
        item = items[0]
        data = item.get("data") or {}
        try:
            latitude = float(data["geo_lat"])
            longitude = float(data["geo_lon"])
        except (KeyError, TypeError, ValueError):
            # Some addresses do not have DaData coordinates. Use a single,
            # user-selected geocoding lookup rather than autocomplete via Nominatim.
            selected_text = item.get("unrestricted_value") or unrestricted_value
            async with geocode_lock:
                delay = 1.1 - (asyncio.get_running_loop().time() - last_geocode_request)
                if delay > 0:
                    await asyncio.sleep(delay)
                last_geocode_request = asyncio.get_running_loop().time()
                try:
                    async with aiohttp.ClientSession(timeout=timeout) as session:
                        async with session.get(
                            "https://nominatim.openstreetmap.org/search",
                            params={"format": "jsonv2", "addressdetails": "1", "limit": "1", "q": selected_text},
                            headers={
                                "User-Agent": "CenaticaBot/1.0 (https://github.com/OleGun07/cenatica-bot)",
                                "Accept-Language": "ru",
                            },
                        ) as response:
                            if response.status != 200:
                                raise web.HTTPBadGateway(text="Could not locate the selected address on the map")
                            matches = await response.json()
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                    raise web.HTTPBadGateway(text="Could not locate the selected address on the map") from None
            if not matches:
                raise web.HTTPNotFound(text="Coordinates for this address were not found")
            latitude, longitude = float(matches[0]["lat"]), float(matches[0]["lon"])

        value = item.get("value") or unrestricted_value
        return web.json_response({
            "display_name": value,
            "lat": latitude,
            "lon": longitude,
        })

    async def geocode(request: web.Request) -> web.Response:
        nonlocal last_geocode_request
        kind = request.match_info["kind"]
        params = request.query
        if kind == "search":
            query = params.get("q", "").strip()
            if len(query) < 5 or len(query) > 200:
                raise web.HTTPBadRequest(text="Invalid search query")
            upstream_url = "https://nominatim.openstreetmap.org/search"
            upstream_params = {"format": "jsonv2", "addressdetails": "1", "limit": "6", "q": query}
        elif kind == "reverse":
            try:
                latitude = float(params["lat"])
                longitude = float(params["lon"])
            except (KeyError, ValueError):
                raise web.HTTPBadRequest(text="Invalid coordinates") from None
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise web.HTTPBadRequest(text="Invalid coordinates")
            upstream_url = "https://nominatim.openstreetmap.org/reverse"
            upstream_params = {
                "format": "jsonv2", "addressdetails": "1",
                "lat": str(latitude), "lon": str(longitude),
            }
        else:
            raise web.HTTPNotFound()
        async with geocode_lock:
            delay = 1.1 - (asyncio.get_running_loop().time() - last_geocode_request)
            if delay > 0:
                await asyncio.sleep(delay)
            last_geocode_request = asyncio.get_running_loop().time()
            timeout = aiohttp.ClientTimeout(total=12)
            try:
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.get(
                        upstream_url,
                        params=upstream_params,
                        headers={
                            "User-Agent": "CenaticaBot/1.0 (https://github.com/OleGun07/cenatica-bot)",
                            "Accept-Language": "ru",
                        },
                    ) as response:
                        if response.status != 200:
                            raise web.HTTPBadGateway(text="Address search provider is unavailable")
                        data = await response.json()
            except (aiohttp.ClientError, asyncio.TimeoutError):
                raise web.HTTPBadGateway(text="Address search provider is unavailable") from None
        if kind == "search":
            import re
            requested_house = re.search(r"(?:^|\s)(\d+[А-Яа-яA-Za-z]?(?:/\d+[А-Яа-яA-Za-z]?)?)\s*$", query)
            requested_house = requested_house.group(1).casefold() if requested_house else None
            results = []
            seen = set()
            for item in data:
                try:
                    address = format_delivery_address(item)
                    parts = item.get("address") or {}
                    house = str(parts.get("house_number") or "").casefold()
                    latitude = float(item["lat"])
                    longitude = float(item["lon"])
                except (KeyError, TypeError, ValueError):
                    continue
                if requested_house and house != requested_house:
                    continue
                if address and address.casefold() not in seen:
                    seen.add(address.casefold())
                    results.append({"display_name": address, "lat": latitude, "lon": longitude})
                if len(results) >= 5:
                    break
            return web.json_response(results)
        if isinstance(data, dict):
            address = format_delivery_address(data)
            if address:
                data["display_name"] = address
        return web.json_response(data)

    async def telegram_webhook(request: web.Request) -> web.Response:
        if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != webhook_secret:
            raise web.HTTPUnauthorized(text="Invalid secret")
        try:
            payload = await request.json()
            update = Update.de_json(payload, telegram_app.bot)
            await telegram_app.update_queue.put(update)
            return web.Response(text="OK")
        except (ValueError, TypeError, KeyError):
            logger.exception("Invalid Telegram webhook payload")
            raise web.HTTPBadRequest(text="Invalid update") from None

    async def address_page(_request: web.Request) -> web.Response:
        from pathlib import Path
        page = Path(__file__).with_name("address_map.html")
        return web.Response(text=page.read_text(encoding="utf-8"), content_type="text/html")

    async def confirm_address(request: web.Request) -> web.Response:
        try:
            payload = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Некорректные данные") from None
        init_data = str(payload.get("init_data", ""))
        user = validate_telegram_init_data(init_data, telegram_app.bot.token)
        if not user:
            raise web.HTTPUnauthorized(text="Сессия Telegram не подтверждена")
        try:
            latitude = float(payload["latitude"])
            longitude = float(payload["longitude"])
            address = str(payload["address"]).strip()
        except (KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest(text="Не удалось прочитать адрес") from None
        if (
            not address or len(address) > 500
            or not (-90 <= latitude <= 90)
            or not (-180 <= longitude <= 180)
        ):
            raise web.HTTPBadRequest(text="Проверьте адрес и положение метки")
        user_id = int(user["id"])
        previous_address = database.get_address(user_id)
        try:
            database.save_address(user_id, address, latitude, longitude)
            saved_address = database.get_address(user_id)
        except Exception:
            logger.exception("Could not save confirmed delivery address")
            raise web.HTTPInternalServerError(text="Не удалось сохранить адрес") from None
        if saved_address != address:
            raise web.HTTPInternalServerError(text="Не удалось проверить сохранение адреса")

        # Clear the pending address prompt created by /start.
        telegram_app.user_data.get(user_id, {}).pop("awaiting_address", None)
        if previous_address and previous_address != saved_address:
            confirmation = "Адрес обновлён"
        elif previous_address == saved_address:
            confirmation = "Адрес подтверждён"
        else:
            confirmation = "Адрес сохранён"

        notification_sent = True
        try:
            await telegram_app.bot.send_message(
                chat_id=user_id,
                text=f"✓ {confirmation}\n\n{saved_address}\n\nТеперь можно выбрать раздел в меню.",
                reply_markup=keyboard(),
            )
        except Exception:
            notification_sent = False
            logger.exception("Address was saved, but Telegram confirmation could not be sent")

        return web.json_response({
            "status": "saved",
            "address": saved_address,
            "notification_sent": notification_sent,
        })

    web_app.router.add_get("/health", health)
    web_app.router.add_get("/geocode/suggest", suggest_address)
    web_app.router.add_post("/geocode/select", select_address)
    web_app.router.add_get("/geocode/{kind:search|reverse}", geocode)
    web_app.router.add_get("/address", address_page)
    web_app.router.add_post("/address/confirm", confirm_address)
    web_app.router.add_post(webhook_path, telegram_webhook)
    return web_app


if __name__ == "__main__":
    asyncio.run(run())
