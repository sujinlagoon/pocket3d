"""Sandbox-only Cashfree read client. Never sends a payment request."""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from decouple import config

class CashfreeError(Exception):
    pass

def probe_credentials():
    app = config('CASHFREE_TEST_APP_ID', default='').strip()
    secret = config('CASHFREE_TEST_SECRET_KEY', default='').strip()
    if not app or not secret:
        raise CashfreeError('Sandbox credentials missing.')
    # A nonexistent order should return an authenticated not-found response.
    request = Request('https://sandbox.cashfree.com/pg/orders/p3d-credential-probe-nonexistent', headers={'x-client-id': app, 'x-client-secret': secret, 'x-api-version': '2023-08-01', 'Accept': 'application/json'})
    try:
        with urlopen(request, timeout=15) as response:
            return response.status == 200
    except HTTPError as exc:
        if exc.code == 404:
            try:
                body = json.loads(exc.read(65536))
            except (ValueError, OSError):
                raise CashfreeError('Unrecognized sandbox response.') from None
            if isinstance(body, dict) and body.get('code') in ('order_not_found', 'order_id_not_found'):
                return True
        raise CashfreeError(f'Sandbox returned HTTP {exc.code}; authentication not confirmed.') from None
    except (URLError, TimeoutError, OSError):
        raise CashfreeError('Sandbox connection failed.') from None
