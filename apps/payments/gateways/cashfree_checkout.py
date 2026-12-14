import json
from decimal import Decimal
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError
from decouple import config

class GatewayError(Exception):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def call(path, payload=None, key=None):
    headers = {'x-client-id':config('CASHFREE_TEST_APP_ID',default=''), 'x-client-secret':config('CASHFREE_TEST_SECRET_KEY',default=''), 'x-api-version':'2025-01-01','Content-Type':'application/json','Accept':'application/json'}
    if not headers['x-client-id'] or not headers['x-client-secret']:
        raise GatewayError('Sandbox credentials missing.')
    if key: headers['x-idempotency-key'] = str(key)
    req = Request('https://sandbox.cashfree.com/pg/orders'+path, data=json.dumps(payload).encode() if payload is not None else None, headers=headers)
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            result=json.loads(response.read(1048576))
        if not isinstance(result,dict): raise ValueError()
        return result
    except (OSError, ValueError, URLError) as exc:
        raise GatewayError('Cashfree request failed. Retry status check.') from exc

def validate(result, order, provider_id):
    try:
        valid = result['order_id']==provider_id and result['order_currency']=='INR' and Decimal(str(result['order_amount']))==order.total
    except (KeyError, ValueError, ArithmeticError, TypeError):
        valid=False
    if not valid: raise GatewayError('Gateway order mismatch.')
    return result

