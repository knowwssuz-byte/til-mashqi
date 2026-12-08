import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from certificate_http import PdfHandler
from cloud_store import PrivateStore


class handler(PdfHandler):
    def get_archive(self):
        return PrivateStore()
