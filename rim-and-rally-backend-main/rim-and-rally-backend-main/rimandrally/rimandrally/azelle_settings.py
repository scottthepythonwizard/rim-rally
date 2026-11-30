"""Settings for Azelle's apps on the full Rim and Rally backend.

Copy this file beside rimandrally/settings.py as azelle_settings.py and set
DJANGO_SETTINGS_MODULE=rimandrally.azelle_settings for manage.py, WSGI and ASGI.
The host supplies payments, staff_api and the shared database and account model.
"""

from django.conf import global_settings
from django.core.exceptions import ImproperlyConfigured

from rimandrally import settings as _host
from rimandrally.settings import *  # Inherit the full project's Django settings.


# The host already registers payments and rest_framework.
INSTALLED_APPS = [*_host.INSTALLED_APPS, "staff_api"]


def _duration(name, default, maximum):
    try:
        value = _host.config(name, default=default, cast=int)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer.") from exc
    if not 1 <= value <= maximum:
        raise ImproperlyConfigured(f"{name} must be between 1 and {maximum}.")
    return value


PAYMENT_HOLD_MINUTES = _duration("PAYMENT_HOLD_MINUTES", 10, 60)
PAYMENT_REVIEW_HOURS = _duration("PAYMENT_REVIEW_HOURS", 24, 168)
PAYMENT_ALLOCATION_GUARD = "staff_api.domain.guard_allocation"

# The staff frontend forwards these cookies and uses this origin for invitations.
FRONTEND_ORIGIN = _host.config("STAFF_APP_ORIGIN", default="http://127.0.0.1:3000").rstrip("/")
CSRF_TRUSTED_ORIGINS = list(getattr(_host, "CSRF_TRUSTED_ORIGINS", ()))
if FRONTEND_ORIGIN not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(FRONTEND_ORIGIN)
SESSION_COOKIE_NAME = "rim_rally_staff"
CSRF_COOKIE_NAME = "rim_rally_csrf"
CSRF_COOKIE_HTTPONLY = True

# Keep the host's preferred hasher first when authenticating imported staff.
PASSWORD_HASHERS = [
    *getattr(_host, "PASSWORD_HASHERS", global_settings.PASSWORD_HASHERS),
    "staff_api.hashers.LegacyScryptHasher",
]

LOGIN_URL = "payments:login"
LOGIN_REDIRECT_URL = "payments:book"
LOGOUT_REDIRECT_URL = "payments:book"