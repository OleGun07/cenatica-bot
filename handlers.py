"""Telegram conversation handlers."""
import logging
import re
from decimal import Decimal, InvalidOperation

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update, WebAppInfo
from telegram.ext import ContextTypes

from catalog import Catalog
from database import Database
from basket_service import compare_saved_basket
from product_selection import selected_product_key
from product_display import format_offer

logger = logging.getLogger(__name__)

MENU = [
    ["Лучшие скидки", "Лучшие цены"],
    ["Категории", "Найти товар"],
    ["Публичный каталог", "Публичные скидки"],
    ["Статус каталога"],
    ["Корзина"],
    ["Добавить в корзину", "Изменить количество"],
    ["Удалить из корзины", "Очистить корзину"],
    ["Сравнить корзину"],
    ["Избранное", "Отслеживание цены"],
    ["Изменить адрес"],
]
MENU_ACTIONS = {item for row in MENU for item in row}
PENDING_KEYS = ("awaiting_address", "awaiting_basket_add", "awaiting_basket_remove",
                "awaiting_basket_quantity", "awaiting_search",
                "awaiting_product_selection", "awaiting_product_quantity",
                "awaiting_category_selection", "awaiting_catalog_import", "awaiting_public_catalog_search",
                "awaiting_public_product_selection", "awaiting_public_product_quantity")


def keyboard():
    return ReplyKeyboardMarkup(MENU, resize_keyboard=True)


def normalize_product_key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip()).casefold()


def clear_pending(context: ContextTypes.DEFAULT_TYPE) -> None:
    for key in PENDING_KEYS:
        context.user_data.pop(key, None)


def parse_quantity(value: str) -> Decimal:
    quantity = Decimal(value.strip().replace(",", "."))
    if not quantity.is_finite() or quantity <= 0 or quantity > 999:
        raise InvalidOperation
    return quantity


def basket_text(items: list[dict]) -> str:
    if not items:
        return "Корзина пока пуста."
    lines = ["Текущая корзина:"]
    for index, item in enumerate(items, start=1):
        lines.append(f"{index}. {item['product_key']} — {item['quantity']}")
    lines.append(
        "\nПозиции из публичных акций пока не подтверждают наличие и цену для адреса доставки. "
        "Сравнение итоговой стоимости заказа станет доступно после подключения адресных цен."
    )
    return "\n".join(lines)


def services_unavailable_text() -> str:
    return (
        "Каталог пока не подключён. Ценатика не показывает тестовые цены "
        "и скидки как реальные предложения.\n\n"
        "Когда появится проверенный источник данных, здесь будут отображаться "
        "товары с учётом адреса доставки."
    )


def address_picker_keyboard(base_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("Открыть карту", web_app=WebAppInfo(url=f"{base_url.rstrip('/')}/address"))]])


def setup_handlers(
    application,
    database: Database,
    catalog: Catalog,
    base_url: str = "https://cenatica-bot.onrender.com",
    catalog_import_admin_ids: frozenset[int] = frozenset(),
) -> None:
    def catalog_status_text(address: str) -> str:
        latest = database.get_latest_catalog_sync("perekrestok", address)
        if not latest:
            return (
                "История импорта по этому адресу отсутствует. "
                "Реальные предложения ещё не загружены."
            )
        if latest.get("finished_at") is None:
            state = "импорт не завершён"
        elif bool(latest.get("complete")):
            state = "полная выгрузка по данным источника"
        else:
            state = "частичная выгрузка; полный ассортимент не подтверждён"
        lines = [
            f"Статус каталога «Перекрёстка»: {state}.",
            f"Адрес: {address}",
            f"Источник: {latest.get('source_name') or 'не указан'}",
            f"Товарных записей: {latest.get('products_seen', 0)}",
            f"Страниц/пакетов: {latest.get('pages_read', 0)}",
            f"Время завершения: {latest.get('finished_at') or 'нет'}",
        ]
        if latest.get("stopped_reason"):
            lines.append(f"Результат: {latest['stopped_reason']}")
        return "\n".join(lines)

    def catalog_completeness_notice(address: str) -> str:
        latest = database.get_latest_catalog_sync("perekrestok", address)
        if not latest or not bool(latest.get("complete")):
            return (
                "Внимание: это частичные данные. Полнота ассортимента "
                "для адреса пока не подтверждена.\n\n"
            )
        return ""

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        clear_pending(context)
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
                "Введите адрес в поиске на карте, выберите подходящий дом и подтвердите точку.",
                reply_markup=address_picker_keyboard(base_url),
            )

    async def my_id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        await update.effective_message.reply_text(
            f"Ваш Telegram ID: {user.id}. "
            "Этот номер нужен только для настройки прав администратора импорта."
        )

    async def import_catalog_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not user or user.id not in catalog_import_admin_ids:
            await update.effective_message.reply_text(
                "Загрузка каталога доступна только назначенному администратору."
            )
            return
        context.user_data["awaiting_catalog_import"] = True
        await update.effective_message.reply_text(
            "Отправьте JSON-файл с разрешённой выгрузкой каталога «Перекрёстка».\n\n"
            "Файл должен содержать provider, address, observed_at, currency, "
            "price_unit, source_name, usage_permission_confirmed и products.\n"
            "Адрес в файле должен совпадать с адресом, сохранённым в боте. "
            "Не отправляйте файлы с персональными данными, cookies или токенами."
        )

    async def handle_catalog_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.effective_message
        user = update.effective_user
        document = message.document if message else None
        if not document or not user:
            return
        if user.id not in catalog_import_admin_ids:
            await message.reply_text("Загрузка каталога доступна только назначенному администратору.")
            return
        if not context.user_data.pop("awaiting_catalog_import", False):
            await message.reply_text("Сначала отправьте команду /import_catalog.")
            return
        filename = (document.file_name or "").casefold()
        if not filename.endswith(".json"):
            await message.reply_text("Поддерживается только JSON-файл.")
            return
        if document.file_size is not None and document.file_size > 10 * 1024 * 1024:
            await message.reply_text("Размер файла не должен превышать 10 МБ.")
            return
        address = database.get_address(user.id)
        if not address:
            await message.reply_text("Сначала сохраните адрес доставки в боте.")
            return

        import json
        from catalog_file_import import CatalogFileImportError, import_catalog_file

        try:
            telegram_file = await context.bot.get_file(document.file_id)
            file_bytes = await telegram_file.download_as_bytearray()
            if len(file_bytes) > 10 * 1024 * 1024:
                raise CatalogFileImportError("Размер файла превышает 10 МБ.")
            payload = json.loads(bytes(file_bytes).decode("utf-8-sig"))
            result = import_catalog_file(
                payload,
                expected_address=address,
                database=database,
            )
        except (UnicodeDecodeError, json.JSONDecodeError):
            await message.reply_text("Файл не является корректным JSON в кодировке UTF-8.")
            return
        except CatalogFileImportError as exc:
            await message.reply_text(f"Импорт отклонён: {exc}")
            return
        except (ValueError, TypeError, KeyError) as exc:
            await message.reply_text(f"Не удалось обработать файл: {exc}")
            return
        except Exception:
            logger.exception("Authorized catalog file import failed")
            await message.reply_text("Ошибка сохранения каталога. Подробности записаны в журнал.")
            return

        status = "полной" if result.complete else "частичной"
        await message.reply_text(
            f"Загружена {status} выгрузка «Перекрёстка».\n"
            f"Адрес: {result.address}\n"
            f"Источник: {result.source_name}\n"
            f"Товарных записей: {result.products_seen}\n"
            f"Время данных: {result.observed_at.isoformat()}\n\n"
            "В выдачу попадут только свежие товары с подтверждённым наличием."
        )

    async def catalog_status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        address = database.get_address(user_id) or ""
        if not address:
            await update.effective_message.reply_text("Сначала сохраните адрес доставки.")
            return
        await update.effective_message.reply_text(
            catalog_status_text(address),
            reply_markup=keyboard(),
        )

    async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        clear_pending(context)
        await update.effective_message.reply_text(
            "Укажите адрес доставки, затем выберите раздел в меню. "
            "Статус источника данных доступен в разделе «Статус каталога». "
            "Корзину можно наполнять вручную.",
            reply_markup=keyboard(),
        )

    async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.effective_message
        if not message or not message.text:
            return
        text = message.text.strip()
        user_id = update.effective_user.id

        # Menu selections always cancel an unfinished text-entry operation.
        if text in MENU_ACTIONS:
            clear_pending(context)

        if text == "Изменить адрес":
            await message.reply_text("Откройте карту, найдите адрес, выберите подходящий дом и подтвердите его. Новый адрес сохранится только после подтверждения на карте.", reply_markup=address_picker_keyboard(base_url))
            return

        if context.user_data.get("awaiting_address"):
            await message.reply_text(
                "Для проверки адреса и сохранения координат откройте карту. "
                "Введите адрес в строку поиска, выберите дом и подтвердите его.",
                reply_markup=address_picker_keyboard(base_url),
            )
            return

        if text == "Избранное":
            favorites = database.get_favorites(user_id)
            if not favorites:
                await message.reply_text(
                    "Избранное пока пусто. Найдите товар, добавьте его в корзину "
                    "и отправьте /favorite, чтобы сохранить.",
                    reply_markup=keyboard(),
                )
            else:
                lines = ["Избранные товары:"]
                for i, item in enumerate(favorites, 1):
                    name = item["product_name"] or "Название пока недоступно"
                    lines.append(f"{i}. {name}")
                lines.append("\nУдалить позицию: /unfavorite номер")
                await message.reply_text("\n".join(lines), reply_markup=keyboard())
            return

        if text == "Корзина":
            await message.reply_text(basket_text(database.get_basket(user_id)), reply_markup=keyboard())
            return

        if text == "Добавить в корзину":
            context.user_data["awaiting_basket_add"] = True
            await message.reply_text(
                "Введите товар и количество через вертикальную черту.\n"
                "Например: Молоко 3,2% 1 л | 2"
            )
            return

        if text == "Изменить количество":
            items = database.get_basket(user_id)
            if not items:
                await message.reply_text("Корзина пуста. Сначала добавьте товар.")
                return
            context.user_data["awaiting_basket_quantity"] = True
            await message.reply_text(
                basket_text(items)
                + "\n\nВведите название товара и новое количество через вертикальную черту. "
                "Например: молоко 1 л | 2,5"
            )
            return

        if context.user_data.pop("awaiting_basket_add", False):
            parts = text.rsplit("|", 1)
            if len(parts) != 2 or not parts[0].strip():
                context.user_data["awaiting_basket_add"] = True
                await message.reply_text("Формат: название товара | количество. Например: Молоко 1 л | 2")
                return
            try:
                quantity = parse_quantity(parts[1])
            except (InvalidOperation, ValueError):
                context.user_data["awaiting_basket_add"] = True
                await message.reply_text("Количество должно быть числом больше 0 и не больше 999.")
                return
            product_key = normalize_product_key(parts[0])
            database.add_basket_item(user_id, product_key, str(quantity))
            await message.reply_text(
                f"Добавлено: {parts[0].strip()} — {quantity}\n\n"
                + basket_text(database.get_basket(user_id)),
                reply_markup=keyboard(),
            )
            return

        if context.user_data.pop("awaiting_basket_quantity", False):
            parts = text.rsplit("|", 1)
            if len(parts) != 2 or not parts[0].strip():
                context.user_data["awaiting_basket_quantity"] = True
                await message.reply_text("Формат: название товара | новое количество.")
                return
            try:
                quantity = parse_quantity(parts[1])
            except (InvalidOperation, ValueError):
                context.user_data["awaiting_basket_quantity"] = True
                await message.reply_text("Количество должно быть числом больше 0 и не больше 999.")
                return
            product_key = normalize_product_key(parts[0])
            if not database.update_basket_quantity(user_id, product_key, str(quantity)):
                context.user_data["awaiting_basket_quantity"] = True
                await message.reply_text("Такой позиции нет в корзине. Проверьте её название и повторите.")
                return
            await message.reply_text(
                "Количество обновлено.\n\n" + basket_text(database.get_basket(user_id)),
                reply_markup=keyboard(),
            )
            return

        if text == "Удалить из корзины":
            if not database.get_basket(user_id):
                await message.reply_text("Корзина уже пуста.")
                return
            context.user_data["awaiting_basket_remove"] = True
            await message.reply_text("Введите название товара так, как оно отображается в корзине.")
            return

        if context.user_data.pop("awaiting_basket_remove", False):
            product_key = normalize_product_key(text)
            if database.remove_basket_item(user_id, product_key):
                await message.reply_text(
                    "Позиция удалена.\n\n" + basket_text(database.get_basket(user_id)),
                    reply_markup=keyboard(),
                )
            else:
                context.user_data["awaiting_basket_remove"] = True
                await message.reply_text("Такой позиции нет. Проверьте название в разделе «Корзина».")
            return

        if text == "Очистить корзину":
            database.clear_basket(user_id)
            await message.reply_text("Корзина очищена.", reply_markup=keyboard())
            return

        if text in {"Лучшие скидки", "Лучшие цены", "Категории", "Найти товар", "Публичный каталог", "Публичные скидки", "Сравнить корзину", "Отслеживание цены"}:
            address = database.get_address(user_id)
            if not address:
                context.user_data["awaiting_address"] = True
                await message.reply_text(
                    "Сначала выберите адрес на карте и подтвердите его.",
                    reply_markup=address_picker_keyboard(base_url),
                )
                return
            if text == "Статус каталога":
                await message.reply_text(
                    catalog_status_text(address),
                    reply_markup=keyboard(),
                )
                return

            if text == "Публичный каталог":
                context.user_data["awaiting_public_catalog_search"] = True
                await message.reply_text(
                    "Введите название товара для поиска в публичном каталоге «Перекрёстка».\n"
                    "Например: творог 5% или яблоки.\n\n"
                    "Важно: эти сведения получены из публичного каталога и не подтверждают "
                    "цену или наличие для адреса доставки 7к1."
                )
                return

            if text == "Публичные скидки":
                rows = database.list_public_discounts(provider="perekrestok", limit=10)
                if not rows:
                    await message.reply_text(
                        "В загруженных публичных снимках пока нет подтверждённых пар "
                        "текущей и прежней цены. Автоматическое обновление каталога ещё не подключено.",
                        reply_markup=keyboard(),
                    )
                    return
                lines = [
                    "Скидки в публичном каталоге «Перекрёстка»:",
                    "Цены и наличие не подтверждены для адреса доставки 7к1."
                ]
                for index, item in enumerate(rows, start=1):
                    saving = item["old_price"] - item["price"]
                    percent = (saving / item["old_price"] * 100).quantize(Decimal("0.1"))
                    line = f"{index}. {item['name']}"
                    if item.get("quantity"):
                        line += f" — {item['quantity']}"
                    line += (
                        f"\\n{item['price']:.2f} ₽ вместо {item['old_price']:.2f} ₽"
                        f" (экономия {saving:.2f} ₽, −{percent}%)"
                    )
                    if item.get("discount_text"):
                        line += f"\\nУсловие: {item['discount_text']}"
                    freshness_labels = {
                        "fresh": "свежий снимок (до 24 часов)",
                        "outdated": "устаревший снимок (от 1 до 7 дней)",
                        "archive": "архивный снимок (старше 7 дней)",
                        "future": "ошибка времени источника",
                        "unknown": "время не подтверждено",
                    }
                    freshness = freshness_labels.get(item.get("freshness"), "время не подтверждено")
                    line += f"\\nСнимок: {item['observed_at']} — {freshness}"
                    if item.get("source_url"):
                        line += f"\\nИсточник: {item['source_url']}"
                    lines.append(line)
                await message.reply_text("\\n\\n".join(lines), reply_markup=keyboard())
                return

            if text == "Категории":
                categories = catalog.categories(address)
                if not categories:
                    await message.reply_text(
                        "Для этого адреса пока нет загруженных категорий. "
                        "Сначала требуется импорт каталога магазина."
                    )
                    return
                context.user_data["catalog_categories"] = categories
                context.user_data["awaiting_category_selection"] = True
                lines = [
                    catalog_completeness_notice(address).strip(),
                    "Категории товаров:",
                ]
                lines = [line for line in lines if line]
                for index, category in enumerate(categories, start=1):
                    lines.append(
                        f"{index}. {category['category_name']} "
                        f"({category['product_count']} товаров)"
                    )
                lines.append("\nОтправьте номер категории.")
                await message.reply_text("\n".join(lines), reply_markup=keyboard())
                return

            if text == "Лучшие скидки":
                products = await catalog.best_discounts(address)
                if not products:
                    await message.reply_text(
                        "Для этого адреса в сохранённом каталоге нет свежих "
                        "подтверждённых публичных скидок. Данные не подставлялись."
                    )
                    return
                lines = [
                    catalog_completeness_notice(address).strip(),
                    "Лучшие публичные скидки по вашему адресу:",
                    "Показываю предложения с подтверждённой старой и текущей ценой.",
                ]
                lines = [line for line in lines if line]
                lines.extend(
                    format_offer(product, index, show_discount=True)
                    for index, product in enumerate(products[:10], start=1)
                )
                await message.reply_text("\n\n".join(lines), reply_markup=keyboard())
                return

            if text == "Лучшие цены":
                products = await catalog.best_prices(address)
                if not products:
                    await message.reply_text(
                        "Для этого адреса в сохранённом каталоге пока нет свежих "
                        "предложений с подтверждённым наличием."
                    )
                    return
                lines = [
                    catalog_completeness_notice(address).strip(),
                    "Самые низкие цены в каталоге по вашему адресу:",
                    "Список отсортирован по цене товара. Сравнение одинаковых "
                    "товаров между магазинами выполняется отдельно.",
                ]
                lines = [line for line in lines if line]
                lines.extend(
                    format_offer(product, index)
                    for index, product in enumerate(products[:10], start=1)
                )
                await message.reply_text("\n\n".join(lines), reply_markup=keyboard())
                return

            if text == "Найти товар":
                context.user_data["awaiting_search"] = True
                await message.reply_text("Введите название товара для поиска.")
                return
            if text == "Сравнить корзину":
                items = database.get_basket(user_id)
                if not items:
                    await message.reply_text("Корзина пуста. Добавьте товары перед сравнением.")
                    return
                if not catalog.is_connected:
                    await message.reply_text(
                        "Каталоги магазинов пока не подключены. Сравнение станет доступно "
                        "после появления проверенных предложений."
                    )
                    return
                results = await compare_saved_basket(database, catalog, user_id, address)
                if not results:
                    await message.reply_text(
                        "Пока нет предложений, которые можно использовать для сравнения."
                    )
                    return
                lines = ["Сравнение корзины по магазинам:"]
                for result in results:
                    if result.total is None:
                        missing = ", ".join(result.missing_product_keys)
                        lines.append(
                            f"\n{result.provider}: неполная корзина. "
                            f"Не найдены: {missing}"
                        )
                    else:
                        lines.append(
                            f"\n{result.provider}: {result.total:.2f} {result.currency}"
                        )
                lines.append(
                    "\n\nРезультаты учитывают только товары с подтверждённым "
                    "соответствием SKU и канонического ID."
                )
                await message.reply_text("\n".join(lines), reply_markup=keyboard())
                return

            if text == "Отслеживание цены":
                await message.reply_text("Отслеживание станет доступно после подключения источников цен.")
                return
            await message.reply_text(services_unavailable_text())
            return

        if context.user_data.pop("awaiting_public_catalog_search", False):
            rows = database.search_public_catalog(text, provider="perekrestok", limit=10)
            if not rows:
                await message.reply_text(
                    "По запросу ничего не найдено в загруженном снимке публичных акций. "
                    "Автоматическое обновление полного каталога пока не подключено.",
                    reply_markup=keyboard(),
                )
                return
            context.user_data["public_search_results"] = rows
            lines = [
                "Результаты публичных акций «Перекрёстка»:",
                "Цены и наличие относятся к публичной странице, не подтверждены для доставки по вашему адресу.",
                "Чтобы добавить товар, отправьте его номер."
            ]
            for index, item in enumerate(rows, start=1):
                line = f"{index}. {item['name']}"
                if item.get("quantity"):
                    line += f" — {item['quantity']}"
                line += f"\\n{item['price']:.2f} ₽"
                if item.get("old_price") and item["old_price"] > item["price"]:
                    saving = item["old_price"] - item["price"]
                    percent = (saving / item["old_price"] * 100).quantize(Decimal("0.1"))
                    line += f" вместо {item['old_price']:.2f} ₽ (−{percent}%)"
                if item.get("discount_text"):
                    line += f"\\nУсловие: {item['discount_text']}"
                line += f"\\nСнимок: {item['observed_at']} — {item['freshness']}"
                lines.append(line)
            context.user_data["awaiting_public_product_selection"] = True
            await message.reply_text("\\n\\n".join(lines), reply_markup=keyboard())
            return

        if context.user_data.pop("awaiting_public_product_selection", False):
            rows = context.user_data.get("public_search_results", [])
            if not text.isdigit() or not 1 <= int(text) <= len(rows):
                context.user_data["awaiting_public_product_selection"] = True
                await message.reply_text(f"Введите номер товара от 1 до {len(rows)}.")
                return
            selected = rows[int(text) - 1]
            context.user_data["selected_public_product"] = selected
            context.user_data["awaiting_public_product_quantity"] = True
            await message.reply_text(
                f"Выбран товар: {selected['name']}\\n"
                f"Цена в публичном снимке: {selected['price']:.2f} ₽\\n"
                "Введите количество. Например: 1 или 2."
            )
            return

        if context.user_data.pop("awaiting_public_product_quantity", False):
            selected = context.user_data.get("selected_public_product")
            if selected is None:
                await message.reply_text("Выбор товара устарел. Повторите поиск.")
                return
            try:
                quantity = parse_quantity(text)
            except (InvalidOperation, ValueError):
                context.user_data["awaiting_public_product_quantity"] = True
                await message.reply_text("Количество должно быть числом больше 0 и не больше 999.")
                return
            product_key = f"Перекрёсток — {selected['name']}"
            database.add_basket_item(user_id, product_key, str(quantity))
            context.user_data.pop("selected_public_product", None)
            context.user_data.pop("public_search_results", None)
            await message.reply_text(
                f"Добавлено в корзину: {selected['name']} — {quantity}\\n"
                "Цена сохранена только как справочная публичная цена; наличие и итог заказа не подтверждены.",
                reply_markup=keyboard(),
            )
            return

        if context.user_data.pop("awaiting_category_selection", False):
            categories = context.user_data.get("catalog_categories", [])
            if not text.isdigit() or not 1 <= int(text) <= len(categories):
                context.user_data["awaiting_category_selection"] = True
                await message.reply_text(f"Введите номер категории от 1 до {len(categories)}.")
                return
            category = categories[int(text) - 1]
            address = database.get_address(user_id) or ""
            products = await catalog.search_category(category["category_id"], address)
            if not products:
                await message.reply_text("В этой категории пока нет доступных предложений.")
                return
            products = products[:10]
            context.user_data["search_results"] = products
            lines = [
                f"Категория: {category['category_name']}",
                "Чтобы добавить товар в корзину, отправьте его номер:"
            ]
            lines.extend(
                format_offer(product, index)
                for index, product in enumerate(products, start=1)
            )
            context.user_data["awaiting_product_selection"] = True
            await message.reply_text("\n\n".join(lines), reply_markup=keyboard())
            return

        if context.user_data.pop("awaiting_product_selection", False):
            products = context.user_data.get("search_results", [])
            if not text.isdigit() or not 1 <= int(text) <= len(products):
                context.user_data["awaiting_product_selection"] = True
                await message.reply_text(f"Введите номер товара от 1 до {len(products)}.")
                return
            selected = products[int(text) - 1]
            context.user_data["selected_product"] = selected
            context.user_data["awaiting_product_quantity"] = True
            await message.reply_text(
                f"Выбран товар: {selected.name}\n"
                f"{selected.provider}: {selected.price} {selected.currency}\n\n"
                "Введите количество. Например: 2 или 0,5."
            )
            return

        if context.user_data.pop("awaiting_product_quantity", False):
            selected = context.user_data.get("selected_product")
            if selected is None:
                await message.reply_text("Выбор товара устарел. Повторите поиск.")
                return
            try:
                quantity = parse_quantity(text)
            except (InvalidOperation, ValueError):
                context.user_data["awaiting_product_quantity"] = True
                await message.reply_text("Количество должно быть числом больше 0 и не больше 999.")
                return
            canonical_id = database.resolve_product_identity(
                selected.provider, selected.external_id
            )
            if canonical_id is None:
                canonical_id = selected_product_key(
                    selected.provider, selected.external_id
                )
                database.register_product_identity(
                    selected.provider, selected.external_id, canonical_id
                )
            database.add_basket_item(user_id, canonical_id, str(quantity))
            context.user_data["last_selected_product_key"] = canonical_id
            context.user_data["last_selected_product_name"] = selected.name
            context.user_data.pop("selected_product", None)
            context.user_data.pop("search_results", None)
            await message.reply_text(
                f"Добавлено в корзину: {selected.name} — {quantity}\n\n"
                + basket_text(database.get_basket(user_id)),
                reply_markup=keyboard(),
            )
            return

        if context.user_data.pop("awaiting_search", False):
            address = database.get_address(user_id) or ""
            if not catalog.is_connected:
                await message.reply_text(services_unavailable_text())
                return
            products = await catalog.search(text, address)
            if not products:
                await message.reply_text("По этому запросу товары не найдены.")
                return
            products = products[:10]
            context.user_data["search_results"] = products
            lines = [
                catalog_completeness_notice(address).strip(),
                "Найдены товары. Чтобы добавить товар в корзину, отправьте его номер:",
            ]
            lines = [line for line in lines if line]
            lines.extend(
                format_offer(product, index)
                for index, product in enumerate(products, start=1)
            )
            context.user_data["awaiting_product_selection"] = True
            await message.reply_text("\n\n".join(lines), reply_markup=keyboard())
            return

        await message.reply_text("Выберите раздел с помощью кнопок меню или отправьте /help.")

    from telegram.ext import CommandHandler, MessageHandler, filters
    from webapp_security import validate_telegram_init_data

    async def handle_web_app_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.effective_message
        if not message or not message.web_app_data:
            return
        import json
        try:
            payload = json.loads(message.web_app_data.data)
            if payload.get("type") != "address_selected":
                raise ValueError("unknown payload")
            user = validate_telegram_init_data(payload.get("init_data", ""), context.bot.token)
            if not user or int(user.get("id", -1)) != update.effective_user.id:
                raise ValueError("invalid Telegram session")
            address = str(payload.get("address", "")).strip()
            latitude, longitude = float(payload["latitude"]), float(payload["longitude"])
            if not address or len(address) > 500 or not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
                raise ValueError("invalid address data")
            database.save_address(user["id"], address, latitude, longitude)
            context.user_data.pop("awaiting_address", None)
            await message.reply_text(f"Адрес сохранён: {address}\nКоординаты записаны. Выберите раздел.", reply_markup=keyboard())
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            await message.reply_text("Не удалось подтвердить адрес. Откройте карту из меню и повторите выбор.")

    application.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, handle_web_app_data))
    application.add_handler(CommandHandler("start", start))
    async def favorite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        product_key = context.user_data.get("last_selected_product_key")
        product_name = context.user_data.get("last_selected_product_name")
        if not product_key:
            await update.effective_message.reply_text(
                "Сначала найдите товар и добавьте его в корзину. "
                "Затем отправьте /favorite."
            )
            return
        added = database.add_favorite(
            update.effective_user.id, product_key, product_name or ""
        )
        if added:
            await update.effective_message.reply_text(
                f"Сохранено в избранное: {product_name}",
                reply_markup=keyboard(),
            )
        else:
            await update.effective_message.reply_text(
                f"Уже есть в избранном: {product_name}",
                reply_markup=keyboard(),
            )

    async def favorites_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        favorites = database.get_favorites(update.effective_user.id)
        if not favorites:
            await update.effective_message.reply_text(
                "Избранное пока пусто.", reply_markup=keyboard()
            )
            return
        lines = ["Избранные товары:"]
        for index, item in enumerate(favorites, 1):
            name = item["product_name"] or "Название пока недоступно"
            lines.append(f"{index}. {name}")
        lines.append("\nУдалить позицию: /unfavorite номер")
        await update.effective_message.reply_text(
            "\n".join(lines), reply_markup=keyboard()
        )

    async def unfavorite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        favorites = database.get_favorites(update.effective_user.id)
        if not favorites:
            await update.effective_message.reply_text(
                "Избранное пока пусто.", reply_markup=keyboard()
            )
            return
        if not context.args or not context.args[0].isdigit():
            await update.effective_message.reply_text(
                "Укажите номер позиции. Например: /unfavorite 2"
            )
            return
        index = int(context.args[0])
        if index < 1 or index > len(favorites):
            await update.effective_message.reply_text(
                f"Введите номер от 1 до {len(favorites)}."
            )
            return
        item = favorites[index - 1]
        database.remove_favorite(
            update.effective_user.id, item["product_key"]
        )
        name = item["product_name"] or "Товар"
        await update.effective_message.reply_text(
            f"Удалено из избранного: {name}", reply_markup=keyboard()
        )

    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("catalog_status", catalog_status_command))
    application.add_handler(CommandHandler("myid", my_id_command))
    application.add_handler(CommandHandler("import_catalog", import_catalog_command))
    application.add_handler(
        MessageHandler(filters.Document.ALL, handle_catalog_document)
    )
    application.add_handler(CommandHandler("favorite", favorite_command))
    application.add_handler(CommandHandler("favorites", favorites_command))
    application.add_handler(CommandHandler("unfavorite", unfavorite_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
