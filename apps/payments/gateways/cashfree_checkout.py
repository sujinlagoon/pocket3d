import json
from decimal import Decimal
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import get_cashfree_config


class GatewayError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(path, payload=None, key=None, mode=None):
    cfg = get_cashfree_config(mode=mode)
    if not cfg or not cfg["app_id"] or not cfg["secret_key"]:
        raise GatewayError("Cashfree credentials missing or live mode disabled.")
    headers = {
        "x-client-id": cfg["app_id"],
        "x-client-secret": cfg["secret_key"],
        "x-api-version": "2025-01-01",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if key:
        headers["x-idempotency-key"] = str(key)
    req = Request(
        cfg["base_url"] + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers=headers,
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            result = json.loads(response.read(1048576))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (OSError, ValueError, URLError) as exc:
        raise GatewayError("Cashfree request failed. Retry status check.") from exc


def validate(result, order, provider_id):
    try:
        valid = (
            result["order_id"] == provider_id
            and result["order_currency"] == "INR"
            and Decimal(str(result["order_amount"])) == order.total
        )
    except (KeyError, ValueError, ArithmeticError, TypeError):
        valid = False
    if not valid:
        raise GatewayError("Gateway order mismatch.")
    return result
