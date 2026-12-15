
import os
import json
import logging
import requests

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
BASE_URL = "https://cenatica-bot.onrender.com"

CLIENT_METADATA_PATH = "/oauth/client-metadata.json"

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


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
        await update.message.reply_text("Введите новый адрес доставки.")
        return

    context.user_data["address"] = text
    await update.message.reply_text(
        f"Адрес сохранён: {text}\n\n"
        "Теперь можно открыть раздел «Лучшие скидки».",
        reply_markup=get_keyboard(),
    )


async def check_lavka(update: Update, context: ContextTypes.DEFAULT_TYPE):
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


async def inspect_lavka(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        response = requests.get(
            "https://lavka.yandex.ru/",
            timeout=20,
            allow_redirects=True,
        )
        title = ""
        if "<title>" in response.text.lower():
            start = response.text.lower().find("<title>") + 7
            end = response.text.lower().find("</title>", start)
            if end > start:
                title = response.text[start:end]

        await update.message.reply_text(
            f"HTTP: {response.status_code}\n"
            f"Конечный URL: {response.url}\n"
            f"Заголовок: {title[:300]}\n"
            f"Размер HTML: {len(response.text)}"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def check_samokat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        response = requests.get(
            "https://samokat.ru/",
            timeout=20,
            allow_redirects=True,
        )
        await update.message.reply_text(
            f"Самокат\nHTTP: {response.status_code}\n"
            f"Конечный URL: {response.url}"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def check_samokat_mcp(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    url = "https://ai.samokat.ru/mcp"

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
            url,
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
    context: ContextTypes.DEFAULT_TYPE,
):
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
            await update.message.reply_text(f"Ошибка {url}: {e}")


async def check_samokat_registration(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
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
            await update.message.reply_text(f"Ошибка {url}: {e}")


async def oauth_metadata(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    metadata_url = BASE_URL + CLIENT_METADATA_PATH

    metadata = {
        "client_id": metadata_url,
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
        "scope": "mcp.samokat.showcase:view",
    }

    await update.message.reply_text(
        "Тестовый OAuth-документ:\n"
        + json.dumps(metadata, ensure_ascii=False, indent=2)
    )


async def check_render_metadata(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    url = BASE_URL + CLIENT_METADATA_PATH

    try:
        response = requests.get(url, timeout=20)
        await update.message.reply_text(
            f"Проверка OAuth-документа на Render\n"
            f"URL: {url}\n"
            f"HTTP: {response.status_code}\n"
            f"Content-Type: {response.headers.get('Content-Type')}\n"
            f"Ответ:\n{response.text[:3000]}"
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not WEBHOOK_SECRET:
        raise RuntimeError("Не задан WEBHOOK_SECRET")

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("checklavka", check_lavka))
    application.add_handler(CommandHandler("inspectlavka", inspect_lavka))
    application.add_handler(CommandHandler("checksamokat", check_samokat))
    application.add_handler(
        CommandHandler("checksamokatmcp", check_samokat_mcp)
    )
    application.add_handler(
        CommandHandler("checksamokatoauth", check_samokat_oauth)
    )
    application.add_handler(
        CommandHandler(
            "checksamokatregistration",
            check_samokat_registration,
        )
    )
    application.add_handler(
        CommandHandler("oauthmetadata", oauth_metadata)
    )
    application.add_handler(
        CommandHandler("checkrendermetadata", check_render_metadata)
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message)
    )

    application.run_webhook(
        listen="0.0.0.0",
        port=int(os.environ.get("PORT", 10000)),
        url_path=WEBHOOK_SECRET,
        webhook_url=f"{BASE_URL}/{WEBHOOK_SECRET}",
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
