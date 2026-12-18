from dataclasses import dataclass
from datetime import timedelta
import hashlib
import hmac
import ipaddress
import json
import logging
import time

from django.conf import settings
from django.db import DatabaseError, OperationalError, transaction
from django.utils import timezone

from .models import LoginRateLimitBucket

logger = logging.getLogger(__name__)

# Bound the transient table. Expired buckets are pruned in small indexed batches.
MAX_BUCKETS = 20_000
EXPIRED_BATCH = 100


@dataclass(frozen=True)
class LoginReservation:
    key: str
    expires_at: object


def _parse_ip(value):
    try:
        address = ipaddress.ip_address(str(value or "").strip())
        return getattr(address, "ipv4_mapped", None) or address
    except ValueError:
        return None


def _client_identity(request):
    """Trust X-Real-IP only from an explicitly configured, verified proxy.

    Never use an arbitrary X-Forwarded-For supplied by the browser. When
    a loopback proxy is unverified, retain per-account throttling but do
    not impose a single IP-wide cap on all of its customers.
    """
    peer = _parse_ip(request.META.get("REMOTE_ADDR"))
    if peer is None:
        return "unknown", False

    trusted = {
        address
        for value in getattr(settings, "LOGIN_RATE_LIMIT_TRUSTED_PROXIES", ())
        if (address := _parse_ip(value)) is not None
    }
    if peer in trusted:
        forwarded = _parse_ip(request.META.get("HTTP_X_REAL_IP"))
        if forwarded is not None:
            return str(forwarded), True
        return str(peer), False

    return str(peer), not peer.is_loopback


def _bucket_key(*parts):
    raw = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    secret = str(settings.SECRET_KEY).encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def _prune_expired(now):
    expired_keys = list(
        LoginRateLimitBucket.objects.filter(expires_at__lte=now)
        .order_by("expires_at", "key")
        .values_list("key", flat=True)[:EXPIRED_BATCH]
    )
    if expired_keys:
        # Recheck expiry: another worker may have renewed a selected bucket.
        LoginRateLimitBucket.objects.filter(
            pk__in=expired_keys, expires_at__lte=now,
        ).delete()


def _locked_bucket(key, now, expires):
    rows = LoginRateLimitBucket.objects.select_for_update()
    bucket = rows.filter(pk=key).first()
    if bucket is None:
        # Capacity guard for a flood of new identities; approximate under
        # simultaneous inserts, but never evict a live bucket to admit guesses.
        if LoginRateLimitBucket.objects.count() >= MAX_BUCKETS:
            return None
        bucket, _ = rows.get_or_create(
            pk=key, defaults={"attempts": 0, "expires_at": expires},
        )
    if bucket.expires_at <= now:
        bucket.attempts = 0
        bucket.expires_at = expires
    return bucket


def _reserve(account_key, ip_key, max_attempts, ip_limit, window):
    now = timezone.now()
    _prune_expired(now)
    expires = now + timedelta(seconds=window)
    with transaction.atomic():
        # Acquire the IP bucket before the account bucket for consistent lock order.
        # No password hashing takes place inside this transaction.
        ip_bucket = _locked_bucket(ip_key, now, expires) if ip_key else None
        if ip_key and (ip_bucket is None or ip_bucket.attempts >= ip_limit):
            return None

        account = _locked_bucket(account_key, now, expires)
        if account is None or account.attempts >= max_attempts:
            return None

        # Reserve before authentication so simultaneous requests cannot all
        # pass a stale read of the counter. Success clears only the account bucket.
        account.attempts += 1
        account.save(update_fields=["attempts", "expires_at"])
        if ip_bucket is not None:
            ip_bucket.attempts += 1
            ip_bucket.save(update_fields=["attempts", "expires_at"])

        return LoginReservation(account.key, account.expires_at)


def reserve_login_attempt(request, scope, identifier=""):
    """Return a reservation, or None when limited/unavailable (fail closed)."""
    if scope not in {"customer", "studio"}:
        raise ValueError("Unknown login rate-limit scope")
    client, known_ip = _client_identity(request)
    normalized = (identifier or "").strip().lower()[:254]
    account_key = _bucket_key("account", scope, normalized, client)
    ip_key = _bucket_key("ip", scope, client) if known_ip else None
    max_attempts = max(1, int(getattr(settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5)))
    ip_limit = max(max_attempts, int(getattr(settings, "LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS", 100)))
    window = max(30, int(getattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)))

    # Retry transient MySQL deadlocks or lock wait timeouts once, outside
    # the failed atomic block. All other DB failures block authentication.
    for attempt in range(2):
        try:
            return _reserve(account_key, ip_key, max_attempts, ip_limit, window)
        except OperationalError as exc:
            if attempt == 0 and exc.args and exc.args[0] in (1205, 1213):
                time.sleep(0.025)
                continue
            logger.warning("Login rate limiter unavailable; login refused", exc_info=True)
            return None
        except DatabaseError:
            logger.warning("Login rate limiter unavailable; login refused", exc_info=True)
            return None
    return None


def clear_login_failures(reservation):
    """Reset a successful account's current window, not the shared IP counter."""
    try:
        LoginRateLimitBucket.objects.filter(
            pk=reservation.key, expires_at=reservation.expires_at,
        ).delete()
    except DatabaseError:
        # A verified login remains valid; the existing limit will expire naturally.
        logger.warning("Could not reset successful login rate-limit bucket", exc_info=True)
