"""Production build hook. Telegram credentials never leave the server."""
import hashlib
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from cloud_store import Conflict, PrivateStore
from cert_config import COMMANDS, DEMO_KEY


def production_host():
    host = os.environ.get("BOT_PUBLIC_HOST") or os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", host):
        raise RuntimeError("The production hostname is missing.")
    return host


def hook_secret(token, host):
    return hmac.new(token.encode(), ("til-mashqi/webhook/v1/" + host).encode(), hashlib.sha256).hexdigest()


def telegram(token, method, payload=None):
    req = urllib.request.Request("https://api.telegram.org/bot" + token + "/" + method,
                                 data=json.dumps(payload or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"Telegram {method} returned HTTP {err.code}.") from None
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise RuntimeError(f"Telegram {method} could not be reached.") from None
    if not answer.get("ok"):
        raise RuntimeError(f"Telegram {method} failed.")
    return answer["result"]


def probe_storage():
    store = PrivateStore()
    key = "service/probe-" + uuid.uuid4().hex + ".json"
    store.put(key, {"v": 1})
    try:
        one, tag = store.read(key)
        if one != {"v": 1}:
            raise RuntimeError("Private storage read failed.")
        store.put(key, {"v": 2}, tag)
        two, _ = store.read(key)
        if two != {"v": 2}:
            raise RuntimeError("Private storage read after write failed.")
        try:
            store.put(key, {"v": 3}, tag)
        except Conflict:
            pass
        else:
            raise RuntimeError("Private storage did not enforce the write precondition.")
        try:
            store.put(key, {"v": 4})
        except Conflict:
            pass
        else:
            raise RuntimeError("Private storage did not enforce create-only writes.")
    finally:
        store.delete_probe(key)
    demo = (Path(__file__).resolve().parent / "assets" / "showcase.pdf").read_bytes()
    existing = store.publish_pdf(DEMO_KEY, demo)
    if existing != demo or store.read_pdf(DEMO_KEY) != demo:
        raise RuntimeError("The published sample PDF did not match the supplied document.")
    print("Private storage and sample PDF verified.", flush=True)


def main():
    if os.environ.get("VERCEL_ENV") != "production":
        print("Preview build, Telegram registration skipped.")
        return
    probe_storage()
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        print("Ready for the production BOT_TOKEN.")
        return
    host = production_host()
    url = "https://" + host + "/api/telegram"
    me = telegram(token, "getMe")
    telegram(token, "setMyShortDescription", {"short_description": "📘 CEFR mashqi. To‘rtta ko‘nikma balini kiriting va QR-kodli namuna sertifikatini PDF shaklida oling."})
    telegram(token, "setMyDescription", {"description": "👋 Assalomu alaykum! Til mashqiga xush kelibsiz.\n\n«Sertifikat tayyorlash»ni bosing va to‘rtta ko‘nikma balini kiriting. Ko‘rib chiqish bepul. Bir PDF 30 000 so‘m ichki balansdan tayyorlanadi. Hisobni Telegram Stars bilan to‘ldirasiz.\n\nBoshlash uchun Start tugmasini bosing."})
    telegram(token, "setMyCommands", {"commands": [
        {"command": command, "description": desc} for command, desc in COMMANDS]})
    telegram(token, "setWebhook", {"url": url, "secret_token": hook_secret(token, host),
                                   "allowed_updates": ["message", "pre_checkout_query", "callback_query"], "max_connections": 6,
                                   "drop_pending_updates": False})
    if telegram(token, "getWebhookInfo").get("url") != url:
        raise RuntimeError("The webhook URL did not match after registration.")
    print("Telegram webhook confirmed for @" + me["username"], flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        # These errors are deliberately sanitized above; never print remote response bodies.
        print(str(err) if isinstance(err, RuntimeError) else type(err).__name__, file=sys.stderr)
        raise SystemExit(1) from None
