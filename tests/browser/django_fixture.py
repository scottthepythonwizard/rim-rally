"""Serve the separate Django checkout with disposable booking data."""
import os
import ssl
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from wsgiref.simple_server import make_server

from django.conf import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.urls import include, path

backend = Path(os.environ["RIM_TEST_BACKEND"]).resolve()
if not (backend / "staff_api" / "api.py").is_file():
    raise ValueError("RIM_TEST_BACKEND must point to the Django directory containing staff_api.")
sys.path.insert(0, str(backend))

with TemporaryDirectory() as directory:
    settings.configure(
        DEBUG=True, SECRET_KEY="test-fixture-only", ALLOWED_HOSTS=["127.0.0.1"],
        ROOT_URLCONF=__name__, INSTALLED_APPS=[
            "django.contrib.auth", "django.contrib.contenttypes", "rest_framework",
            "payments", "staff_api", "smart_search",
        ],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3",
                               "NAME": str(Path(directory) / "integration-demo.sqlite3")}},
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        TIME_ZONE="Asia/Manila", USE_TZ=True,
        PAYMENT_HOLD_MINUTES=10, PAYMENT_REVIEW_HOURS=24,
        PAYMENT_ALLOCATION_GUARD="staff_api.domain.guard_allocation",
        FILE_UPLOAD_MAX_MEMORY_SIZE=6 * 1024 * 1024,
    )
    app = get_wsgi_application()
    urlpatterns = [path("api/", include("staff_api.urls")), path("api/", include("smart_search.urls"))]
    call_command("migrate", interactive=False, verbosity=0)
    call_command("prepare_integration_demo", verbosity=0)
    with make_server("127.0.0.1", 8421, app) as server:
        if os.environ.get("RIM_TEST_CERT"):
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(os.environ["RIM_TEST_CERT"], os.environ["RIM_TEST_KEY"])
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            server.base_environ["HTTPS"] = "on"
        server.serve_forever()
