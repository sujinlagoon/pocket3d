import base64
import hashlib
import hmac
import json
from decimal import Decimal
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import get_razorpay_config


class RazorpayGatewayError(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(path, payload=None, *, mode=None, method=None):
    cfg = get_razorpay_config(mode=mode)
    if not cfg or not cfg["key_id"] or not cfg["key_secret"]:
        raise RazorpayGatewayError("Razorpay credentials missing or live mode disabled.")
    creds = base64.b64encode(f"{cfg['key_id']}:{cfg['key_secret']}".encode("utf-8")).decode("ascii")
    headers = {
        "Authorization": f"Basic {creds}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = Request(
        cfg["base_url"] + path,
        data=data,
        headers=headers,
        method=method or ("POST" if payload is not None else "GET"),
    )
    try:
        with build_opener(_NoRedirect()).open(req, timeout=15) as response:
            result = json.loads(response.read(1048576))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (OSError, ValueError, URLError) as exc:
        raise RazorpayGatewayError("Razorpay request failed. Retry verification.") from exc


def validate_order_response(result, order, provider_order_id):
    expected_paise = int((Decimal(order.total) * 100).quantize(Decimal("1")))
    try:
        valid = (
            result["id"] == provider_order_id
            and result["currency"] == "INR"
            and int(result["amount"]) == expected_paise
        )
    except (KeyError, ValueError, TypeError, ArithmeticError):
        valid = False
    if not valid:
        raise RazorpayGatewayError("Razorpay order mismatch.")
    return result


def verify_payment_signature(*, razorpay_order_id, razorpay_payment_id, razorpay_signature, key_secret):
    if not key_secret or not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
        return False
    msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(key_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature)


def verify_webhook_signature(*, raw_body, signature, webhook_secret):
    if not webhook_secret or not signature:
        return False
    expected = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
