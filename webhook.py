"""Process one authenticated Telegram update using durable per-chat drafts."""
import base64
import copy
import time
import uuid

from bot import TelegramError
from cloud_store import Conflict
from dialog import Dialog
from payments import Payments, financial_update
from register import production_host


class CloudDialog(Dialog):
    def __init__(self, store, namespace, previous, api, origin, payments):
        self.store, self.namespace, self.api = store, namespace, api
        self.draft = copy.deepcopy(previous["draft"])
        self.navigation = list(previous.get("navigation") or [])
        self.archive, self.origin = store, origin
        self.payments = payments

    def load_navigation(self, chat):
        return self.navigation

    def save_navigation(self, chat, path):
        self.navigation = path

    def reserve(self, code):
        try:
            self.store.put(f"{self.namespace}/ids/{code}.json", {"issued": True})
            return True
        except Conflict:
            return False

    def load(self, chat):
        if self.draft is None:
            return None
        encoded = self.draft.get("photo")
        return self.draft["state"], base64.b64decode(encoded) if encoded else None

    def save(self, chat, state, photo):
        self.draft = {"state": state, "photo": base64.b64encode(photo).decode() if photo else None}

    def clear(self, chat):
        self.draft = None


def process_update(update, api, store, bot_id, origin=None):
    payments = Payments(store, bot_id)
    if financial_update(update, api, payments):
        return
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id, number = chat.get("id"), msg.get("message_id")
    if chat.get("type") != "private" or type(chat_id) is not int or type(number) is not int or number <= 0:
        return
    namespace = "bot-" + str(bot_id)
    key = f"{namespace}/chats/{chat_id}.json"
    # Briefly wait for a concurrent message to commit its draft before re-reading.
    for wait in (0.06, 0.15, 0.30, None):
        previous, version = store.read(key)
        previous = previous or {"last": 0, "draft": None}
        if number <= previous["last"]:
            return
        if previous.get("lease_until", 0) <= time.time():
            lock = {**previous, "owner": uuid.uuid4().hex, "lease_until": int(time.time()) + 100}
            try:
                owned = store.put(key, lock, version)
                break
            except Conflict:
                pass
        if wait is None:
            raise Conflict()
        time.sleep(wait)
    dialog = CloudDialog(store, namespace, previous, api, origin or ("https://" + production_host()), payments)
    try:
        dialog.handle(msg, existing_chat=bool(previous["last"]), account_known=previous.get("wallet",False))
    except TelegramError as err:
        if err.code in (400, 403) and err.method in ("sendMessage", "sendDocument", "sendPhoto", "sendInvoice"):
            dialog.draft = previous["draft"]
            dialog.navigation = previous.get("navigation")
            if err.code == 400:
                try:
                    api.message(chat_id, "Yuborish amalga oshmadi. /yangi yoki /pdfs orqali qayta urining.")
                except TelegramError as notice:
                    if notice.code not in (400,403):
                        store.put(key, previous, owned)
                        raise
        else:
            store.put(key, previous, owned)
            raise
    except Exception:
        store.put(key, previous, owned)
        raise
    store.put(key, {"last": number, "draft": dialog.draft, "navigation": dialog.navigation, "wallet": True}, owned)
