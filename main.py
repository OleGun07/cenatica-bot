
import os
import json
import logging
import asyncio
import urllib.request
import urllib.error

from html.parser import HTMLParser
from urllib.parse import urljoin

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# --------------------------------------------------
# НАСТРОЙКИ
# --------------------------------------------------

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
RENDER_URL = os.getenv("RENDER_EXTERNAL_URL")
PORT = int(os.getenv("PORT", "10000"))

SAMOKAT_MCP_URL = "https://ai.samokat.ru/mcp"
SAMOKAT_AUTH_URL = "https://auth.samokat.ru"


# --------------------------------------------------
# ДЕМО-ДАННЫЕ
# --------------------------------------------------

DEALS = [
    {
        "name": "Молоко 2,5%",
        "store": "Магазин А",
        "price": 69,
        "old_price": 99,
    },
    {
        "name": "Сыр российский",
        "store": "Магазин Б",
        "price": 299,
        "old_price": 399,
    },
    {
        "name": "Макароны",
        "store": "Магазин В",
        "price": 59,
        "old_price": 89,
    },
]


# --------------------------------------------------
# ТОВАРЫ И МЕНЮ
# --------------------------------------------------

def format_deal(deal):
    discount = round(
        (deal["old_price"] - deal["price"])
        / deal["old_price"] * 100
    )

    saving = deal["old_price"] - deal["price"]

    return (
        f"Товар: {deal['name']}\n"
        f"Магазин: {deal['store']}\n"
        f"Цена: {deal['price']} ₽\n"
        f"Старая цена: {deal['old_price']} ₽\n"
        f"Скидка: {discount}%\n"
        f"Экономия: {saving} ₽"
    )


async def show_menu(message, context):
    address = context.user_data.get("address", "Не указан")

    keyboard = [
        [
            InlineKeyboardButton(
                "Лучшие скидки",
                callback_data="deals",
            )
        ],
        [
            InlineKeyboardButton(
                "Изменить адрес",
                callback_data="change_address",
            )
        ],
    ]

    await message.reply_text(
        f"Адрес доставки: {address}\n\nВыбери раздел:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["awaiting_address"] = True

    await update.message.reply_text(
        "Привет! Я Ценатика.\n\n"
        "Помогаю находить скидки и сравнивать цены.\n\n"
        "Укажи город, улицу и номер дома.\n"
        "Например: Москва, Тверская улица, дом 10"
    )


async def receive_address(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not context.user_data.get("awaiting_address"):
        return

    address = update.message.text.strip()

    if len(address) < 8:
        await update.message.reply_text(
            "Адрес слишком короткий. Укажи город, улицу и дом."
        )
        return

    context.user_data["address"] = address
    context.user_data["awaiting_address"] = False

    await update.message.reply_text("Адрес сохранён.")
    await show_menu(update.message, context)


async def show_deals(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    for deal in DEALS:
        await query.message.reply_text(format_deal(deal))


async def handle_buttons(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    if query.data == "change_address":
        context.user_data["awaiting_address"] = True

        await query.message.reply_text(
            "Укажи новый адрес доставки:\n"
            "Город, улица и номер дома."
        )


# --------------------------------------------------
# HTML-ПАРСЕР
# --------------------------------------------------

class SiteHTMLParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.title = ""
        self.in_title = False
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag == "title":
            self.in_title = True

        if tag == "script" and attrs.get("src"):
            self.scripts.append(attrs["src"])

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


# --------------------------------------------------
# ИЗУЧЕНИЕ САЙТОВ
# --------------------------------------------------

def inspect_site(url, site_name):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ru-RU,ru;q=0.9",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            html = response.read(1000000).decode(
                "utf-8",
                errors="ignore",
            )

            final_url = response.geturl()
            status = response.status

        parser = SiteHTMLParser()
        parser.feed(html)

        lower_html = html.lower()

        keywords = [
            "catalog",
            "product",
            "search",
            "api",
            "graphql",
            "price",
            "offer",
            "basket",
        ]

        lines = [
            f"Сайт: {site_name}",
            f"HTTP: {status}",
            f"Размер HTML: {len(html)} символов",
            f"Конечный адрес: {final_url}",
            f"Заголовок: {parser.title.strip() or 'Не найден'}",
            "",
            "Ключевые слова:",
        ]

        for word in keywords:
            lines.append(f"{word}: {lower_html.count(word)}")

        lines.append("")
        lines.append(f"JavaScript-файлов: {len(parser.scripts)}")

        for script in parser.scripts[:10]:
            lines.append(urljoin(final_url, script))

        return "\n".join(lines)

    except urllib.error.HTTPError as error:
        return f"{site_name}: HTTP {error.code}"

    except Exception as error:
        logging.warning("Ошибка проверки %s: %s", site_name, error)
        return f"{site_name}: ошибка {type(error).__name__}"


# --------------------------------------------------
# ЯНДЕКС ЛАВКА
# --------------------------------------------------

async def check_lavka(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text("Проверяю Яндекс Лавку...")

    result = await asyncio.to_thread(
        inspect_site,
        "https://lavka.yandex.ru/",
        "Яндекс Лавка",
    )

    await update.message.reply_text(result[:3500])


async def inspect_lavka(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text("Изучаю HTML Яндекс Лавки...")

    result = await asyncio.to_thread(
        inspect_site,
        "https://lavka.yandex.ru/",
        "Яндекс Лавка",
    )

    for index in range(0, len(result), 3500):
        await update.message.reply_text(result[index:index + 3500])


# --------------------------------------------------
# САМОКАТ
# --------------------------------------------------

async def check_samokat(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text("Проверяю сайт Самоката...")

    result = await asyncio.to_thread(
        inspect_site,
        "https://samokat.ru/",
        "Самокат",
    )

    for index in range(0, len(result), 3500):
        await update.message.reply_text(result[index:index + 3500])


# --------------------------------------------------
# ПРОВЕРКА MCP
# --------------------------------------------------

def check_samokat_mcp():
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {
                "name": "cenatica-test",
                "version": "1.0.0",
            },
        },
    }

    request = urllib.request.Request(
        SAMOKAT_MCP_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "User-Agent": "Cenatica/1.0",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            body = response.read(12000).decode(
                "utf-8",
                errors="replace",
            )

            return (
                f"HTTP: {response.status}\n"
                f"Тип ответа: {response.headers.get('Content-Type')}\n"
                f"Ответ:\n{body[:5000]}"
            )

    except urllib.error.HTTPError as error:
        body = error.read(8000).decode(
            "utf-8",
            errors="replace",
        )

        return (
            f"HTTP: {error.code}\n"
            f"WWW-Authenticate: "
            f"{error.headers.get('WWW-Authenticate')}\n"
            f"Ответ:\n{body[:3000]}"
        )

    except Exception as error:
        return f"Ошибка MCP: {type(error).__name__}"


async def checksamokatmcp(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        "Проверяю MCP-сервер Самоката..."
    )

    result = await asyncio.to_thread(check_samokat_mcp)

    await update.message.reply_text(result[:3500])


# --------------------------------------------------
# НОВАЯ ПРОВЕРКА OAUTH-МЕТАДАННЫХ
# --------------------------------------------------

def check_samokat_oauth():
    urls = [
        (
            "OAuth Authorization Server Metadata",
            "https://auth.samokat.ru/.well-known/oauth-authorization-server",
        ),
        (
            "OpenID Connect Discovery",
            "https://auth.samokat.ru/.well-known/openid-configuration",
        ),
    ]

    results = []

    for name, url in urls:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Cenatica/1.0",
                "Accept": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                body = response.read(20000).decode(
                    "utf-8",
                    errors="replace",
                )

                try:
                    data = json.loads(body)

                    important_fields = [
                        "issuer",
                        "authorization_endpoint",
                        "token_endpoint",
                        "registration_endpoint",
                        "scopes_supported",
                        "response_types_supported",
                        "grant_types_supported",
                        "code_challenge_methods_supported",
                        "token_endpoint_auth_methods_supported",
                    ]

                    lines = [
                        f"{key}: {json.dumps(data[key], ensure_ascii=False)}"
                        for key in important_fields
                        if key in data
                    ]

                    details = "\n".join(lines)

                    if not details:
                        details = body[:4000]

                except json.JSONDecodeError:
                    details = body[:4000]

                results.append(
                    f"{name}\n"
                    f"HTTP: {response.status}\n"
                    f"{details}\n"
                )

        except urllib.error.HTTPError as error:
            body = error.read(3000).decode(
                "utf-8",
                errors="replace",
            )

            results.append(
                f"{name}\n"
                f"HTTP: {error.code}\n"
                f"{body[:1000]}\n"
            )

        except Exception as error:
            results.append(
                f"{name}\n"
                f"Ошибка: {type(error).__name__}\n"
            )

    return "\n".join(results)


async def checksamokatoauth(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        "Изучаю официальные настройки авторизации Самоката..."
    )

    result = await asyncio.to_thread(check_samokat_oauth)

    for index in range(0, len(result), 3500):
        await update.message.reply_text(result[index:index + 3500])


# --------------------------------------------------
# ЗАПУСК БОТА
# --------------------------------------------------

def main():

    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not WEBHOOK_SECRET:
        raise RuntimeError("Не задан WEBHOOK_SECRET")

    if not RENDER_URL:
        raise RuntimeError("Не задан RENDER_EXTERNAL_URL")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("checklavka", check_lavka))
    app.add_handler(CommandHandler("inspectlavka", inspect_lavka))
    app.add_handler(CommandHandler("checksamokat", check_samokat))
    app.add_handler(CommandHandler("checksamokatmcp", checksamokatmcp))
    app.add_handler(CommandHandler("checksamokatoauth", checksamokatoauth))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_address,
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            show_deals,
            pattern="^deals$",
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            handle_buttons,
            pattern="^change_address$",
        )
    )

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=WEBHOOK_SECRET,
        webhook_url=f"{RENDER_URL}/{WEBHOOK_SECRET}",
        secret_token=WEBHOOK_SECRET,
    )


if __name__ == "__main__":
    main()
