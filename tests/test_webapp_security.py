import hashlib
import hmac
import json
import time
import unittest
from urllib.parse import urlencode

from webapp_security import validate_telegram_init_data


class TelegramWebAppSecurityTests(unittest.TestCase):
    def make_init_data(self, token, user=None, auth_date=None):
        values = {
            "auth_date": str(auth_date or int(time.time())),
            "query_id": "test-query",
            "user": json.dumps(user or {"id": 123, "first_name": "Test"}, separators=(",", ":")),
        }
        check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
        secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        return urlencode(values)

    def test_accepts_valid_signed_user(self):
        token = "123456:example-token"
        data = self.make_init_data(token)
        self.assertEqual(validate_telegram_init_data(data, token)["id"], 123)

    def test_rejects_modified_payload(self):
        token = "123456:example-token"
        data = self.make_init_data(token).replace("first_name%22%3A%22Test", "first_name%22%3A%22Other")
        self.assertIsNone(validate_telegram_init_data(data, token))

    def test_rejects_expired_auth_date(self):
        token = "123456:example-token"
        data = self.make_init_data(token, auth_date=int(time.time()) - 90000)
        self.assertIsNone(validate_telegram_init_data(data, token))

    def test_rejects_wrong_token(self):
        self.assertIsNone(validate_telegram_init_data(self.make_init_data("right"), "wrong"))

    def test_rejects_empty_data(self):
        self.assertIsNone(validate_telegram_init_data("", "token"))


if __name__ == "__main__":
    unittest.main()
