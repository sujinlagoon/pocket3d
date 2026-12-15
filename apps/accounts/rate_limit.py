import hashlib

from django.conf import settings
from django.core.cache import cache


def _client_ip(request):
    return (request.META.get("REMOTE_ADDR") or "").strip()[:64]


def _rate_key(scope, identifier, request):
    raw = f"{scope}:{(identifier or '').strip().lower()}:{_client_ip(request)}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"pocket3d:auth_rl:{scope}:{digest}"


def is_login_rate_limited(request, scope, identifier=""):
    max_attempts = max(1, int(getattr(settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5)))
    key = _rate_key(scope, identifier, request)
    attempts = cache.get(key, 0)
    return attempts >= max_attempts


def record_login_failure(request, scope, identifier=""):
    window = max(30, int(getattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)))
    key = _rate_key(scope, identifier, request)
    attempts = cache.get(key, 0) + 1
    cache.set(key, attempts, window)
    return attempts


def clear_login_failures(request, scope, identifier=""):
    cache.delete(_rate_key(scope, identifier, request))
