from decouple import config
from django.conf import settings


def credentials_ready(code, mode):
    if code == "cod":
        return True
    if code not in ("cashfree", "razorpay") or mode not in ("test", "live"):
        return False
    if mode == "live" and not config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool):
        return False
    prefix = code.upper() + "_" + mode.upper() + "_"
    names = ("APP_ID", "SECRET_KEY") if code == "cashfree" else ("KEY_ID", "KEY_SECRET", "WEBHOOK_SECRET")
    return all(bool(config(prefix + n, default="").strip()) for n in names)


def gateway_runtime_allowed(code, mode):
    if code == "cod":
        return True
    if code not in ("cashfree", "razorpay") or mode not in ("test", "live"):
        return False
    if mode == "test":
        return bool(settings.DEBUG or config("PAYMENTS_ALLOW_SANDBOX", default=False, cast=bool))
    return bool(config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool) and credentials_ready(code, "live"))


def active_gateway_mode(code, default="test"):
    if not config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool):
        return default
    from apps.payments.models import PaymentMethod

    mode = (
        PaymentMethod.objects.filter(code=code, enabled=True)
        .values_list("mode", flat=True)
        .first()
    )
    return mode or default


def get_cashfree_config(mode=None):
    mode = mode or ("live" if (not settings.DEBUG and config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool)) else "test")
    if mode == "live":
        if not config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool):
            return None
        return {
            "mode": "live",
            "app_id": config("CASHFREE_LIVE_APP_ID", default="").strip(),
            "secret_key": config("CASHFREE_LIVE_SECRET_KEY", default="").strip(),
            "base_url": "https://api.cashfree.com/pg/orders",
        }
    return {
        "mode": "test",
        "app_id": config("CASHFREE_TEST_APP_ID", default="").strip(),
        "secret_key": config("CASHFREE_TEST_SECRET_KEY", default="").strip(),
        "base_url": "https://sandbox.cashfree.com/pg/orders",
    }


def get_razorpay_config(mode=None):
    mode = mode or ("live" if (not settings.DEBUG and config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool)) else "test")
    if mode == "live":
        if not config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool):
            return None
        return {
            "mode": "live",
            "key_id": config("RAZORPAY_LIVE_KEY_ID", default="").strip(),
            "key_secret": config("RAZORPAY_LIVE_KEY_SECRET", default="").strip(),
            "webhook_secret": config("RAZORPAY_LIVE_WEBHOOK_SECRET", default="").strip(),
            "base_url": "https://api.razorpay.com/v1",
        }
    return {
        "mode": "test",
        "key_id": config("RAZORPAY_TEST_KEY_ID", default="").strip(),
        "key_secret": config("RAZORPAY_TEST_KEY_SECRET", default="").strip(),
        "webhook_secret": config("RAZORPAY_TEST_WEBHOOK_SECRET", default="").strip(),
        "base_url": "https://api.razorpay.com/v1",
    }
