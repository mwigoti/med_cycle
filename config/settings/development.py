from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F403

SECRET_KEY = env.str("SECRET_KEY", default=get_random_secret_key())  # noqa: F405
DEBUG = env.bool("DEBUG", default=True)  # noqa: F405
SPECTACULAR_SETTINGS = {  # noqa: F405
    **SPECTACULAR_SETTINGS,  # noqa: F405
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],
}
