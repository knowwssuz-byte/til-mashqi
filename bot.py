"""Start the bot with python bot.py, or render a local example with --demo."""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

import httpx

from cloud_store import Conflict, StorageError
from cert_config import COMMANDS, DEMO_KEY, SITE, local_origin, pdf_url
from certificate_http import LocalArchive, start_local_site
from dialog import Dialog
from payments import financial_update, invoice_secret
from report import MAX_PHOTO_BYTES, PhotoError, certificate_image, demo_data, render

class TelegramError(Exception):
    def __init__(self, method, code, retry_after=0, *, already_refunded=False, message_unchanged=False):
        super().__init__(f"{method} (Telegram {code})")
        self.method, self.code, self.retry_after = method, code, retry_after
        self.already_refunded = already_refunded
        self.message_unchanged = message_unchanged


def markup(keys):
    if keys is None:
        return {}
    if not keys:
        return {"reply_markup": {"remove_keyboard": True}}
    return {"reply_markup": {"keyboard": keys, "resize_keyboard": True}}


class Telegram:
    def __init__(self, token, client, *, test_server=False):
        # Telegram embeds credentials in every request URL. HTTPX otherwise emits
        # the entire URL to an INFO-level root handler on managed runtimes.
        logging.getLogger("httpx").disabled = True
        logging.getLogger("httpcore").setLevel(logging.CRITICAL + 1)
        self.client = client
        self.test_server = test_server
        self.bot_id = token.split(":", 1)[0]
        self.invoice_key = invoice_secret(token)
        suffix = "/test/" if test_server else "/"
        self.endpoint = "https://api.telegram.org/bot" + token + suffix
        self.files = "https://api.telegram.org/file/bot" + token + suffix

    def call(self, method, payload=None, files=None):
        values = payload or {}
        if files:
            fields = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                      for k, v in values.items()}
            response = self.client.post(self.endpoint + method, data=fields, files=files)
        else:
            response = self.client.post(self.endpoint + method, json=values)
        try:
            reply = response.json()
        except ValueError:
            raise TelegramError(method, response.status_code if response.is_error else 502) from None
        if not isinstance(reply, dict):
            raise TelegramError(method, 502)
        if not reply.get("ok"):
            raise TelegramError(method, reply.get("error_code", response.status_code),
                                (reply.get("parameters") or {}).get("retry_after", 0),
                                already_refunded="CHARGE_ALREADY_REFUNDED" in str(reply.get("description","")).upper(),
                                message_unchanged="MESSAGE IS NOT MODIFIED" in str(reply.get("description","")).upper())
        return reply["result"]

    def message(self, chat, text, keys=None):
        self.call("sendMessage", {"chat_id": chat, "text": text, **markup(keys)})

    def document(self, chat, filename, content, caption, keys=None):
        self.call("sendDocument", {"chat_id": chat, "caption": caption, **markup(keys)},
                  {"document": (filename, content, "application/pdf")})

    def photo(self, chat, jpeg, caption, keys=None):
        self.call("sendPhoto", {"chat_id": chat, "caption": caption, **markup(keys)},
                  {"photo": ("Sertifikat.jpg", jpeg, "image/jpeg")})

    def download(self, file_id):
        try:
            meta = self.call("getFile", {"file_id": file_id})
        except TelegramError as err:
            if err.code == 400:
                raise PhotoError("Telegram suratni ocholmadi. Uni rasm sifatida qayta yuboring.") from None
            raise
        if meta.get("file_size", 0) > MAX_PHOTO_BYTES:
            raise PhotoError("Surat 10 MB gacha bo‘lishi kerak.")
        if not meta.get("file_path"):
            raise PhotoError("Suratni yuklab bo‘lmadi. Qayta yuboring.")
        with self.client.stream("GET", self.files + meta["file_path"]) as response:
            if response.status_code in (400, 404):
                raise PhotoError("Suratni qayta biriktiring.")
            if not response.is_success:
                raise TelegramError("download", response.status_code)
            data = bytearray()
            for chunk in response.iter_bytes(64 * 1024):
                if len(data) + len(chunk) > MAX_PHOTO_BYTES:
                    raise PhotoError("Surat 10 MB gacha bo‘lishi kerak.")
                data.extend(chunk)
        return bytes(data)


class Poller:
    def __init__(self, db, api, archive, origin):
        self.db, self.api = db, api
        self.dialog = Dialog(db, api, archive, origin)
        db.execute("""CREATE TABLE IF NOT EXISTS cursor_state (
                   id INTEGER PRIMARY KEY, next_id INTEGER, handled_at INTEGER)""")

    def offset(self):
        row = self.db.execute("SELECT next_id, handled_at FROM cursor_state WHERE id=1").fetchone()
        # Telegram may restart update numbering after a full week of inactivity.
        return row[0] if row and time.time() - row[1] < 6 * 86400 else None

    def acknowledge(self, update_id):
        self.db.execute("INSERT OR REPLACE INTO cursor_state VALUES (1,?,?)",
                        (update_id + 1, int(time.time())))

    def once(self):
        offset = self.offset()
        params = {"timeout": 30, "allowed_updates": ["message", "pre_checkout_query", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        for update in self.api.call("getUpdates", params):
            update_id = update["update_id"]
            if offset is not None and update_id < offset:
                continue
            msg = update.get("message") or {}
            try:
                # The draft and poll cursor advance together only after a successful reply.
                with self.db:
                    if financial_update(update, self.api, self.dialog.payments):
                        self.acknowledge(update_id)
                        continue
                    chat = msg.get("chat") or {}
                    seen = False
                    if chat.get("type") == "private" and type(chat.get("id")) is int:
                        seen = self.dialog.archive.has_visit(chat["id"])
                        self.dialog.archive.visit(chat["id"])
                    self.dialog.handle(msg, existing_chat=seen)
                    self.acknowledge(update_id)
            except TelegramError as err:
                if err.code not in (400, 403) or err.method not in ("sendMessage", "sendDocument", "sendPhoto", "sendInvoice"):
                    raise
                chat = (msg.get("chat") or {}).get("id")
                with self.db:
                    if err.code != 403 and chat is not None:
                        # Keep the last valid draft if Telegram rejects one outgoing message.
                        try:
                            self.api.message(chat, "Yuborish amalga oshmadi. /start bilan davom eting.")
                        except TelegramError as again:
                            if again.code not in (400, 403):
                                raise
                    self.acknowledge(update_id)
            offset = update_id + 1


def retry(action):
    delay = 1
    while True:
        try:
            return action()
        except TelegramError as error:
            if error.code == 401:
                raise SystemExit("Token qabul qilinmadi. @BotFather bergan tokenni tekshiring.") from None
            if error.code == 409:
                raise SystemExit("409: shu botning boshqa polling nusxasini to‘xtating yoki "
                                 "oldingi webhookni uzing, keyin qayta ishga tushiring.") from None
            if error.code == 429:
                wait = max(1, error.retry_after)
            elif error.code >= 500 or error.code == 408:
                wait = delay
            else:
                raise SystemExit(f"Telegram so‘rovni qabul qilmadi ({error.method}, {error.code}).") from None
        except (httpx.TransportError, sqlite3.OperationalError, Conflict, StorageError):
            wait = delay
        print(f"Telegram bilan aloqa uzildi. {wait} soniyadan so‘ng qayta uriniladi.", file=sys.stderr)
        time.sleep(wait)
        delay = min(delay * 2, 30)


def main():
    parser = argparse.ArgumentParser(description="QR-kodli namuna sertifikatini tayyorlash")
    parser.add_argument("--demo", metavar="PDF", nargs="?", const="Sertifikat_namuna.pdf",
                        help="Tokensiz mahalliy namuna yaratish")
    parser.add_argument("--test-server", action="store_true", help="Telegram sinov serveri va alohida sinov balansi")
    args = parser.parse_args()
    if args.demo:
        target = Path(args.demo)
        url = pdf_url(SITE, DEMO_KEY)
        if target.suffix.lower() == ".png":
            certificate_image(demo_data(), None, url, scale=300/72).save(target, "PNG", dpi=(300, 300))
        else:
            target.write_bytes(render(demo_data(), None, url))
        print(f"Namuna tayyor: {target}")
        return

    token = (os.environ.get("TEST_BOT_TOKEN" if args.test_server else "BOT_TOKEN") or "").strip()
    if not token and sys.stdin.isatty():
        token = getpass.getpass("@BotFather bergan tokenni kiriting (ekranda ko‘rinmaydi): ").strip()
    if not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]+", token):
        raise SystemExit("BOT_TOKEN qiymatini belgilang yoki botni terminalda ochib tokenni kiriting.")
    store = Path(os.environ.get("BOT_DATA_DIR") or Path(__file__).resolve().parent / "data")
    if args.test_server:
        store = store / "telegram-test"
    store.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=httpx.Timeout(50, connect=12)) as client:
        api = Telegram(token, client, test_server=args.test_server)
        me = retry(lambda: api.call("getMe"))
        api.username = me["username"]
        webhook = retry(lambda: api.call("getWebhookInfo"))
        if webhook.get("url"):
            raise SystemExit("Bu token uchun webhook faol. Eski webhookni uzing yoki "
                             "yangi bot tokenidan foydalaning.")
        retry(lambda: api.call("setMyCommands", {"commands": [
            {"command": name, "description": title} for name, title in COMMANDS]}))
        port = int(os.environ.get("CERT_PORT", "8080"))
        origin = local_origin(port)
        archive = LocalArchive(store / f"pdf_{me['id']}")
        server = start_local_site(archive, origin, os.environ.get("CERT_LISTEN_HOST", "127.0.0.1"), port, telegram_api=api)
        with server, closing(sqlite3.connect(store / f"bot_{me['id']}.sqlite3", timeout=20)) as db:
            poller = Poller(db, api, archive, origin)
            print(f"@{me['username']} ishga tushdi. Telegramda /start bosing.", flush=True)
            while True:
                retry(poller.once)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBot to‘xtatildi.")
