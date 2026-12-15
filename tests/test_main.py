import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

from aiohttp.test_utils import TestClient, TestServer

from database import Database

from main import _build_web_app


class MainHttpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database_dir = tempfile.TemporaryDirectory()
        self.database = Database(self.database_dir.name + "/test.sqlite3")
        self.database.initialize()
        self.telegram_app = MagicMock()
        self.telegram_app.bot = MagicMock()
        self.telegram_app.update_queue = MagicMock()
        self.telegram_app.update_queue.put = AsyncMock()
        self.client = TestClient(
            TestServer(_build_web_app(self.telegram_app, "test-secret", self.database))
        )
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.database_dir.cleanup()

    async def test_health_returns_ok(self):
        response = await self.client.get("/health")
        self.assertEqual(response.status, 200)
        self.assertEqual(
            await response.json(),
            {"status": "ok", "service": "cenatica-bot"},
        )

    async def test_webhook_rejects_missing_secret(self):
        response = await self.client.post(
            "/telegram/test-secret", json={"update_id": 1}
        )
        self.assertEqual(response.status, 401)
        self.telegram_app.update_queue.put.assert_not_awaited()

    async def test_webhook_accepts_valid_secret_and_queues_update(self):
        response = await self.client.post(
            "/telegram/test-secret",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.text(), "OK")
        self.telegram_app.update_queue.put.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
