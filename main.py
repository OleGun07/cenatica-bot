
import os
import json
import logging
import asyncio

from aiohttp import web
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
PORT = int(os.getenv("PORT", "10000"))

BASE_URL = "https://cenatica-bot.onrender.com"
WEBHOOK_PATH = f"/{WEBHOOK_SECRET}"

CLIENT_METADATA_URL = (
    BASE_URL + "/oauth/client-metadata.json"
)

OAUTH_METADATA = {
    "client_id": CLIENT_METADATA_URL,
    "client_name": "Ценатика",
    "client_uri": BASE_URL,
    "redirect_uris": [
        BASE_URL + "/oauth/callback"
    ],
    "grant_types": [
        "authorization_code",
        "refresh_token"
    ],
    "response_types": [
        "code"
    ],
    "token_endpoint_auth_method": "none",
    "scope": "mcp.samokat.showcase:view"
}

DEALS = [
    {
        "name": "Молоко Домик в деревне 2,5%, 930 мл",
        "price": 49,
        "old_price": 99,
        "store": "Яндекс Лавка",
    },
    {
        "name": "Молоко Домик в деревне 2,5%, 950 г",
        "price": 69,
        "old_price": 139,
        "store": "Яндекс Лавка",
    },
]


def get_keyboard():
    return ReplyKeyboardMarkup(
        [
            ["Лучшие скидки"],
            ["Изменить адрес"],
        ],
        resize_keyboard=True,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Ценатика — сравнение цен и скидок.\n\n"
        "Для начала укажите адрес доставки.",
        reply_markup=get_keyboard(),
    )


async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    text = update.message.text.strip()

    if text == "Лучшие скидки":
        lines = ["Лучшие скидки:\n"]

        for item in DEALS:
            discount = round(
                (1 - item["price"] / item["old_price"]) * 100
            )

            lines.append(
                f'{item["name"]}\n'
                f'{item["store"]}\n'
                f'{item["price"]} ₽ вместо {item["old_price"]} ₽ '
                f'(-{discount}%)\n'
            )

        await update.message.reply_text("\n".join(lines))
        return

    if text == "Изменить адрес":
        await update.message.reply_text(
            "Введите новый адрес доставки."
        )
        return

    context.user_data["address"] = text

    await update.message.reply_text(
        f"Адрес сохранён: {text}\n\n"
        "Теперь можно открыть раздел «Лучшие скидки».",
        reply_markup=get_keyboard(),
    )


async def check_lavka(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    import requests

    try:
        response = requests.get(
            "https://lavka.yandex.ru/",
            timeout=20,
            allow_redirects=True,
        )

        await update.message.reply_text(
            f"Яндекс Лавка\n"
            f"HTTP: {response.status_code}\n"
            f"Конечный URL: {response.url}\n"
            f"Размер ответа: {len(response.text)} символов"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def inspect_lavka(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    import requests

    try:
        response = requests.get(
            "https://lavka.yandex.ru/",
            timeout=20,
            allow_redirects=True,
        )

        title = ""
        page = response.text.lower()

        if "<title>" in page:
            start_index = page.find("<title>") + 7
            end_index = page.find("</title>", start_index)

            if end_index > start_index:
                title = response.text[start_index:end_index]

        await update.message.reply_text(
            f"HTTP: {response.status_code}\n"
            f"Конечный URL: {response.url}\n"
            f"Заголовок: {title[:300]}\n"
            f"Размер HTML: {len(response.text)}"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def check_samokat(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    import requests

    try:
        response = requests.get(
            "https://samokat.ru/",
            timeout=20,
            allow_redirects=True,
        )

        await update.message.reply_text(
            f"Самокат\n"
            f"HTTP: {response.status_code}\n"
            f"Конечный URL: {response.url}"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def check_samokat_mcp(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    import requests

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {
                "name": "Cenatica",
                "version": "0.1.0",
            },
        },
    }

    try:
        response = requests.post(
            "https://ai.samokat.ru/mcp",
            json=payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            timeout=20,
        )

        await update.message.reply_text(
            f"HTTP: {response.status_code}\n"
            f"WWW-Authenticate: "
            f"{response.headers.get('WWW-Authenticate', 'нет')}\n"
            f"Ответ:\n{response.text[:2500]}"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def check_samokat_oauth(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    import requests

    urls = [
        "https://auth.samokat.ru/.well-known/oauth-authorization-server",
        "https://auth.samokat.ru/.well-known/openid-configuration",
    ]

    for url in urls:
        try:
            response = requests.get(url, timeout=20)

            await update.message.reply_text(
                f"URL: {url}\n"
                f"HTTP: {response.status_code}\n"
                f"{response.text[:3000]}"
            )
        except Exception as e:
            await update.message.reply_text(
                f"Ошибка {url}: {e}"
            )


async def check_samokat_registration(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    import requests

    urls = [
        "https://auth.samokat.ru/.well-known/oauth-authorization-server",
        "https://ai.samokat.ru/.well-known/oauth-protected-resource/mcp",
    ]

    for url in urls:
        try:
            response = requests.get(url, timeout=20)

            await update.message.reply_text(
                f"URL: {url}\n"
                f"HTTP: {response.status_code}\n"
                f"{response.text[:5000]}"
            )
        except Exception as e:
            await update.message.reply_text(
                f"Ошибка {url}: {e}"
            )


async def check_render_metadata(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.message.reply_text(
        "OAuth-документ будет доступен по адресу:\n"
        + CLIENT_METADATA_URL
    )


async def oauth_metadata(request):
    return web.json_response(
        OAUTH_METADATA,
        headers={
            "Cache-Control": "public, max-age=300"
        }
    )


async def oauth_callback(request):
    return web.Response(
        text=(
            "OAuth callback пока не настроен. "
            "Это тестовый адрес для проверки публикации метаданных."
        ),
        status=501,
        content_type="text/plain",
    )


async def health(request):
    return web.json_response({
        "status": "ok",
        "service": "cenatica-bot"
    })


async def telegram_webhook(request):
    if request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    ) != WEBHOOK_SECRET:
        raise web.HTTPUnauthorized(text="Invalid secret")

    try:
        data = await request.json()
        update = Update.de_json(
            data,
            application.bot
        )
        await application.update_queue.put(update)

        return web.Response(text="OK")

    except Exception:
        logger.exception("Webhook update error")
        raise web.HTTPBadRequest(text="Invalid update")


application = None


async def main():
    global application

    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not WEBHOOK_SECRET:
        raise RuntimeError("Не задан WEBHOOK_SECRET")

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )
    application.add_handler(
        CommandHandler("checklavka", check_lavka)
    )
    application.add_handler(
        CommandHandler("inspectlavka", inspect_lavka)
    )
    application.add_handler(
        CommandHandler("checksamokat", check_samokat)
    )
    application.add_handler(
        CommandHandler("checksamokatmcp", check_samokat_mcp)
    )
    application.add_handler(
        CommandHandler("checksamokatoauth", check_samokat_oauth)
    )
    application.add_handler(
        CommandHandler(
            "checksamokatregistration",
            check_samokat_registration
        )
    )
    application.add_handler(
        CommandHandler(
            "checkrendermetadata",
            check_render_metadata
        )
    )
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    await application.initialize()
    await application.start()

    web_app = web.Application()
    web_app.router.add_get(
        "/oauth/client-metadata.json",
        oauth_metadata
    )
    web_app.router.add_get(
        "/oauth/callback",
        oauth_callback
    )
    web_app.router.add_get(
        "/health",
        health
    )
    web_app.router.add_post(
        WEBHOOK_PATH,
        telegram_webhook
    )

    runner = web.AppRunner(web_app)
    await runner.setup()

    site = web.TCPSite(
        runner,
        host="0.0.0.0",
        port=PORT
    )
    await site.start()

    await application.bot.set_webhook(
        url=BASE_URL + WEBHOOK_PATH,
        secret_token=WEBHOOK_SECRET,
        drop_pending_updates=True
    )

    logger.info("Cenatica HTTP server started on port %s", PORT)
    logger.info("OAuth metadata URL: %s", CLIENT_METADATA_URL)

    try:
        await asyncio.Event().wait()
    finally:
        await application.bot.delete_webhook()
        await runner.cleanup()
        await application.stop()
        await application.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
