import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from admin_http import AdminRoutes
from certificate_http import PdfHandler
from cloud_store import PrivateStore
from cert_config import SITE


class handler(AdminRoutes,PdfHandler):
    def get_archive(self):
        return PrivateStore()

    def site_origin(self):
        host = os.environ.get('VERCEL_PROJECT_PRODUCTION_URL')
        return 'https://' + host if host else SITE

    do_GET = do_HEAD = do_POST = AdminRoutes.guarded_admin
