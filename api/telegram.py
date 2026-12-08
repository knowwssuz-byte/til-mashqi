import hmac
import json
import os
import sys
import time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bot import Telegram, TelegramError
from cloud_store import Conflict, PrivateStore
from payments import Payments
from wallet import PRICE, REWARD
from register import hook_secret, production_host
from report import template_info
from webhook import process_update


_TELEGRAM_HTTP = httpx.Client(timeout=httpx.Timeout(14, connect=6))


@lru_cache(maxsize=2)
def status_for(bucket):
    # Read the deployed source page and its field font during readiness checks.
    template_info()
    prefix = {"service": "Til mashqi", "format": "sample-certificate-pdf", "template": "uploaded-pdf"}
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        return {**prefix, "state": "awaiting_bot_token"}
    host = production_host()
    try:
        with httpx.Client(timeout=httpx.Timeout(12, connect=6)) as client:
            api = Telegram(token, client)
            me = api.call("getMe")
            info = api.call("getWebhookInfo")
    except (TelegramError, httpx.TransportError):
        return {**prefix, "state": "telegram_unavailable"}
    if (info.get("url") != "https://" + host + "/api/telegram" or
            not {"message","pre_checkout_query","callback_query"}.issubset(info.get("allowed_updates") or [])):
        return {**prefix, "state": "webhook_pending"}
    commerce = Payments(PrivateStore(), me["id"])
    return {**prefix, "state": "active", "telegram": "https://t.me/" + me["username"],
            "payments":{"currency":"XTR","stars":commerce.rate(),"credit":PRICE,"pdf_price":PRICE,"referral":REWARD}}


class handler(BaseHTTPRequestHandler):
    def reply(self, status, value):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        try:
            status = status_for(int(time.time()) // 60)
        except Exception as err:
            print("Readiness check:", type(err).__name__, flush=True)
            return self.reply(503, {"state": "service_unavailable"})
        return self.reply(200, status)

    def do_POST(self):
        token = os.environ.get("BOT_TOKEN", "").strip()
        if not token:
            return self.reply(503, {"state": "awaiting_bot_token"})
        auth = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        expected = hook_secret(token, production_host())
        if not hmac.compare_digest(auth.encode(), expected.encode()):
            return self.reply(403, {"ok": False})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 512 * 1024:
                return self.reply(413, {"ok": False})
            data = json.loads(self.rfile.read(n))
            if not isinstance(data, dict) or type(data.get("update_id")) is not int:
                return self.reply(400, {"ok": False})
        except (ValueError, UnicodeError):
            return self.reply(400, {"ok": False})
        try:
            api = Telegram(token, _TELEGRAM_HTTP)
            process_update(data, api, PrivateStore(), token.split(":", 1)[0])
        except Conflict:
            print("Webhook retry: chat state conflict", flush=True)
            return self.reply(503, {"ok": False})
        except Exception as err:
            # Keep Telegram URLs, credentials, portraits and chat data out of request logs.
            print("Webhook retry:", type(err).__name__, flush=True)
            return self.reply(503, {"ok": False})
        return self.reply(200, {"ok": True})
