"""Telegram conversation handlers."""
import logging

from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

from catalog import Catalog
from database import Database

logger = logging.getLogger(__name__)

MENU = [
    ["Лучшие скидки", "Лучшие цены"],
    ["Найти товар", "Сравнить корзину"],
    ["Избранное", "Отслеживание цены"],
    ["Изменить адрес"],
]


def keyboard():
    return ReplyKeyboardMarkup(MENU, resize_keyboard=True)


def services_unavailable_text() -> str:
    return (
        "Каталог пока не подключён. Ценатика не показывает тестовые цены "
        "и скидки как реальные предложения.\n\n"
        "Когда появится проверенный источник данных, здесь будут отображаться "
        "товары с учётом адреса доставки."
    )


def setup_handlers(application, database: Database, catalog: Catalog) -> None:
    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        address = database.get_address(user_id)
        if address:
            await update.effective_message.reply_text(
                f"Ценатика\nАдрес доставки: {address}\n\nВыберите раздел.",
                reply_markup=keyboard(),
            )
        else:
            context.user_data["awaiting_address"] = True
            await update.effective_message.reply_text(
                "Ценатика сравнивает цены и скидки в сервисах доставки.\n"
                "Для начала укажите город, улицу и номер дома.",
                reply_markup=keyboard(),
            )

    async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.effective_message.reply_text(
            "Укажите адрес доставки, затем выберите раздел в меню. "
            "Сейчас источники товарных каталогов ещё не подключены."
        )

    async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.effective_message
        if not message or not message.text:
            return
        text = message.text.strip()
        user_id = update.effective_user.id

        if text == "Изменить адрес":
            context.user_data["awaiting_address"] = True
            await message.reply_text("Введите новый адрес: город, улица и номер дома.")
            return

        if context.user_data.get("awaiting_address"):
            if len(text) < 5:
                await message.reply_text("Адрес слишком короткий. Укажите город, улицу и номер дома.")
                return
            database.save_address(user_id, text)
            context.user_data["awaiting_address"] = False
            await message.reply_text(
                f"Адрес сохранён: {text}\n\nВыберите раздел. "
                "Доступность доставки будет проверяться после подключения источников.",
                reply_markup=keyboard(),
            )
            return

        address = database.get_address(user_id)
        if text in {"Лучшие скидки", "Лучшие цены", "Найти товар", "Сравнить корзину", "Избранное", "Отслеживание цены"}:
            if not address:
                context.user_data["awaiting_address"] = True
                await message.reply_text("Сначала укажите адрес доставки: город, улица и номер дома.")
                return
            if text == "Найти товар":
                context.user_data["awaiting_search"] = True
                await message.reply_text("Введите название товара для поиска.")
                return
            if text == "Сравнить корзину":
                await message.reply_text(
                    "Сравнение корзины будет доступно после подключения каталогов. "
                    "Сейчас цены не загружаются."
                )
                return
            if text == "Избранное":
                await message.reply_text("Избранное появится после подключения поиска товаров.")
                return
            if text == "Отслеживание цены":
                await message.reply_text("Отслеживание станет доступно после подключения источников цен.")
                return
            await message.reply_text(services_unavailable_text())
            return

        if context.user_data.pop("awaiting_search", False):
            if not catalog.is_connected:
                await message.reply_text(services_unavailable_text())
                return
            products = await catalog.search(text, address or "")
            if not products:
                await message.reply_text("По этому запросу товары не найдены.")
                return
            lines = []
            for product in products[:10]:
                suffix = f" (вместо {product.old_price} ₽)" if product.old_price else ""
                lines.append(f"{product.name}\n{product.provider}: {product.price} ₽{suffix}")
            await message.reply_text("\n\n".join(lines))
            return

        await message.reply_text("Выберите раздел с помощью кнопок меню или отправьте /help.")

    from telegram.ext import CommandHandler, MessageHandler, filters
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
