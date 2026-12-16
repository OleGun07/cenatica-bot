"""Application configuration loaded from environment variables."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    bot_token: str
    webhook_secret: str
    base_url: str
    port: int
    database_path: str
    catalog_import_admin_ids: frozenset[int]

    @classmethod
    def from_env(cls) -> "Settings":
        bot_token = os.getenv("BOT_TOKEN", "").strip()
        webhook_secret = os.getenv("WEBHOOK_SECRET", "").strip()
        base_url = os.getenv("BASE_URL", "https://cenatica-bot.onrender.com").rstrip("/")
        if not bot_token:
            raise RuntimeError("Не задана переменная окружения BOT_TOKEN")
        if not webhook_secret:
            raise RuntimeError("Не задана переменная окружения WEBHOOK_SECRET")
        raw_admin_ids = os.getenv("CATALOG_IMPORT_ADMIN_IDS", "").strip()
        admin_ids: set[int] = set()
        if raw_admin_ids:
            for token in raw_admin_ids.split(","):
                value = token.strip()
                if not value.isdigit() or int(value) <= 0:
                    raise RuntimeError(
                        "CATALOG_IMPORT_ADMIN_IDS должен содержать Telegram ID "
                        "через запятую"
                    )
                admin_ids.add(int(value))
        return cls(
            bot_token=bot_token,
            webhook_secret=webhook_secret,
            base_url=base_url,
            port=int(os.getenv("PORT", "10000")),
            database_path=os.getenv("DATABASE_PATH", "cenatica.db"),
            catalog_import_admin_ids=frozenset(admin_ids),
        )
