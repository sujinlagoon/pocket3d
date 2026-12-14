from .base import *


DEBUG = False

# HTTPS security
SECURE_SSL_REDIRECT = True

SESSION_COOKIE_SECURE = True

CSRF_COOKIE_SECURE = True

SECURE_CONTENT_TYPE_NOSNIFF = True

X_FRAME_OPTIONS = "DENY"

# Database connection management
DATABASES["default"]["CONN_MAX_AGE"] = 60

DATABASES["default"]["CONN_HEALTH_CHECKS"] = True