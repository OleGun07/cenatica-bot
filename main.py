"""Cenatica Telegram bot and HTTP webhook entry point."""
import asyncio
import logging

from aiohttp import web
from telegram import Update
from telegram.ext import Application

from catalog import Catalog
from config import Settings
from database import Database
from handlers import setup_handlers

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("cenatica")


async def run() -> None:
    settings = Settings.from_env()
    database = Database(settings.database_path)
    database.initialize()
    catalog = Catalog()

    telegram_app = Application.builder().token(settings.bot_token).build()
    setup_handlers(telegram_app, database, catalog)

    await telegram_app.initialize()
    await telegram_app.start()

    web_app = web.Application()
    webhook_path = f"/telegram/{settings.webhook_secret}"

    async def health(_request):
        return web.json_response({"status": "ok", "service": "cenatica-bot"})

    async def telegram_webhook(request):
        if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != settings.webhook_secret:
            raise web.HTTPUnauthorized(text="Invalid secret")
        try:
            payload = await request.json()
            update = Update.de_json(payload, telegram_app.bot)
            await telegram_app.update_queue.put(update)
            return web.Response(text="OK")
        except Exception:
            logger.exception("Failed to process Telegram webhook payload")
            raise web.HTTPBadRequest(text="Invalid update")

    web_app.router.add_get("/health", health)
    web_app.router.add_post(webhook_path, telegram_webhook)

    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=settings.port)
    await site.start()

    await telegram_app.bot.set_webhook(
        url=f"{settings.base_url}{webhook_path}",
        secret_token=settings.webhook_secret,
        drop_pending_updates=True,
    )
    logger.info("Cenatica started on port %s", settings.port)

    try:
        await asyncio.Event().wait()
    finally:
        await telegram_app.bot.delete_webhook()
        await runner.cleanup()
        await telegram_app.stop()
        await telegram_app.shutdown()


if __name__ == "__main__":
    asyncio.run(run())
