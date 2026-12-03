
import os
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
RENDER_URL = os.getenv("RENDER_EXTERNAL_URL")
PORT = int(os.getenv("PORT", "10000"))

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


def format_deal(deal):
    discount = round(
        (deal["old_price"] - deal["price"])
        / deal["old_price"] * 100
    )
    saving = deal["old_price"] - deal["price"]

    return (
        f"🛒 {deal['name']}\n"
        f"🏪 {deal['store']}\n"
        f"💰 Цена: {deal['price']} ₽\n"
        f"Старая цена: {deal['old_price']} ₽\n"
        f"🔥 Скидка: {discount}%\n"
        f"Экономия: {saving} ₽"
    )


async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    keyboard = [
        [
            InlineKeyboardButton(
                "🔥 Лучшие скидки",
                callback_data="deals",
            )
        ]
    ]

    await update.message.reply_text(
        "Привет! Я Ценатика 🛒\n\n"
        "Помогаю находить скидки и сравнивать цены.\n\n"
        "Выбери нужный раздел:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def show_deals(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    for deal in DEALS:
        await query.message.reply_text(format_deal(deal))


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not WEBHOOK_SECRET:
        raise RuntimeError("Не задан WEBHOOK_SECRET")

    if not RENDER_URL:
        raise RuntimeError("Не задан RENDER_EXTERNAL_URL")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        CallbackQueryHandler(show_deals, pattern="^deals$")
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
