"""Draft records and immutable PDF documents in the private Vercel Blob store."""
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request

from cert_config import KEY_PATTERN, LEGACY_PDF_PREFIX, PDF_PREFIX


class Conflict(Exception):
    """A record was created or changed by a different invocation."""


class StorageError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PrivateStore:
    def __init__(self):
        token = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
        parts = token.split("_", 4)
        if len(parts) != 5 or parts[:3] != ["vercel", "blob", "rw"] or not re.fullmatch(r"[a-zA-Z0-9]+", parts[3]):
            raise StorageError("Private storage is not configured.")
        self.headers = {"Authorization": "Bearer " + token, "x-api-version": "13",
                        "x-vercel-blob-store-id": parts[3]}
        self.origin = "https://" + parts[3].lower() + ".private.blob.vercel-storage.com/"
        self.control = "https://vercel.com/api/blob"
        self.http = urllib.request.build_opener(NoRedirect())

    def request(self, method, url, extra=None, data=None):
        headers = {**self.headers, **(extra or {})}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.http.open(req, timeout=12) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            with err:
                return err.code, err.headers, err.read(12_000)
        except (urllib.error.URLError, TimeoutError) as err:
            raise StorageError("Private storage is unreachable.") from None

    def read_bytes(self, key):
        revision = secrets.token_hex(8) if key.endswith(".json") else "0"
        url = self.origin + urllib.parse.quote(key, safe="/") + "?cache=" + revision
        status, headers, raw = self.request("GET", url, {"Cache-Control":"no-cache"})
        if status == 404:
            return None, None
        if status != 200 or not headers.get("ETag"):
            raise StorageError(f"Private read returned {status}.")
        return raw, headers["ETag"]

    def read(self, key):
        raw, tag = self.read_bytes(key)
        return (json.loads(raw), tag) if raw is not None else (None, None)

    def put(self, key, value, previous=None):
        raw = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
        return self.write_bytes(key, raw, "application/json", previous)

    def write_bytes(self, key, raw, content_type, previous=None):
        headers = {"x-vercel-blob-access": "private", "x-content-type": content_type,
                   "x-cache-control-max-age": "60", "x-add-random-suffix": "0",
                   "x-allow-overwrite": "1" if previous is not None else "0"}
        if previous is not None:
            headers["x-if-match"] = previous
        url = self.control + "/?" + urllib.parse.urlencode({"pathname": key})
        status, _, out = self.request("PUT", url, headers, raw)
        if status in (409, 412) or (status == 400 and (
                b"already exist" in out.lower() or b"precondition" in out.lower())):
            raise Conflict()
        if status not in (200, 201):
            raise StorageError(f"Private write returned {status}.")
        etag = json.loads(out).get("etag")
        if not etag:
            raise StorageError("Private write returned no ETag.")
        return etag

    @staticmethod
    def pdf_path(key, prefix=PDF_PREFIX):
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError("Invalid certificate key.")
        return f"{prefix}{key}.pdf"

    def read_pdf(self, key):
        raw, _ = self.read_bytes(self.pdf_path(key))
        if raw is None:
            raw, _ = self.read_bytes(self.pdf_path(key, LEGACY_PDF_PREFIX))
        if raw is not None and not raw.startswith(b"%PDF-"):
            raise StorageError("Invalid stored certificate.")
        return raw

    def publish_pdf(self, key, content):
        try:
            self.write_bytes(self.pdf_path(key), content, "application/pdf")
        except Conflict:
            # A previous attempt may already have stored the file before Telegram replied.
            stored = self.read_pdf(key)
            if stored is None:
                raise StorageError("Published certificate could not be read.")
            return stored
        return content

    def delete_probe(self, key):
        if not key.startswith("service/probe-"):
            raise ValueError("Expected a deployment probe key.")
        body = json.dumps({"urls": [self.origin + key]}).encode()
        status, _, _ = self.request("POST", self.control + "/delete",
                                    {"content-type": "application/json"}, body)
        if status not in (200, 204):
            raise StorageError(f"Probe deletion returned {status}.")

    def list_items(self, prefix):
        cursor = None
        while True:
            query = {"prefix": prefix, "limit": 1000}
            if cursor:
                query["cursor"] = cursor
            status, _, raw = self.request("GET", self.control + "/?" + urllib.parse.urlencode(query))
            if status != 200:
                raise StorageError(f"Private list returned {status}.")
            page = json.loads(raw)
            yield from page["blobs"]
            if not page.get("hasMore"):
                break
            next_cursor = page.get("cursor")
            if not next_cursor or next_cursor == cursor:
                raise StorageError("Private list returned an invalid page cursor.")
            cursor = next_cursor
