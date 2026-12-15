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
    shopoclick_json_url: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        bot_token = os.getenv("BOT_TOKEN", "").strip()
        webhook_secret = os.getenv("WEBHOOK_SECRET", "").strip()
        base_url = os.getenv("BASE_URL", "https://cenatica-bot.onrender.com").rstrip("/")
        if not bot_token:
            raise RuntimeError("Не задана переменная окружения BOT_TOKEN")
        if not webhook_secret:
            raise RuntimeError("Не задана переменная окружения WEBHOOK_SECRET")
        shopoclick_json_url = os.getenv("SHOPOCLICK_JSON_URL", "").strip()
        if shopoclick_json_url and not shopoclick_json_url.startswith(("https://", "http://")):
            raise RuntimeError("SHOPOCLICK_JSON_URL должен быть HTTP(S)-адресом")
        return cls(
            bot_token=bot_token,
            webhook_secret=webhook_secret,
            base_url=base_url,
            port=int(os.getenv("PORT", "10000")),
            database_path=os.getenv("DATABASE_PATH", "cenatica.db"),
            shopoclick_json_url=shopoclick_json_url,
        )
