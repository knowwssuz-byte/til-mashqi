import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from admin_http import AdminRoutes
from certificate_http import PdfHandler
from cloud_store import PrivateStore
from register import production_host


class handler(AdminRoutes,PdfHandler):
    def get_archive(self):
        return PrivateStore()

    def site_origin(self):
        return 'https://' + production_host()

    def bot_identity(self):
        return os.environ['BOT_TOKEN'].split(':',1)[0]

    do_GET = do_HEAD = do_POST = AdminRoutes.guarded_admin
