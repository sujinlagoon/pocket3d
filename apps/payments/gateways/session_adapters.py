"""Request/response contracts for offline tests. No network transport is installed."""
from decimal import Decimal

class GatewayContractError(ValueError):
    pass

def build_request(gateway, order):
    amount = Decimal(order.total)
    if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal('0.01')) or order.currency != 'INR':
        raise GatewayContractError('Invalid order amount or currency')
    if gateway == 'cashfree':
        return {'order_id': order.order_number, 'order_amount': str(amount), 'order_currency': 'INR', 'customer_details': {'customer_id': str(order.user_id), 'customer_phone': order.shipping_phone_number}}
    if gateway == 'razorpay':
        return {'amount': int(amount * 100), 'currency': 'INR', 'receipt': order.order_number[:40]}
    raise GatewayContractError('Unknown gateway')

def parse_session(gateway, response):
    if not isinstance(response, dict):
        raise GatewayContractError('Invalid response')
    if gateway == 'cashfree':
        keys = ('order_id', 'payment_session_id')
    elif gateway == 'razorpay':
        keys = ('id',)
    else:
        raise GatewayContractError('Unknown gateway')
    if any(not isinstance(response.get(k), str) or not response[k].strip() for k in keys):
        raise GatewayContractError('Missing session fields')
    return {k: response[k] for k in keys}

def simulate_session(gateway, order, mock_transport):
    return parse_session(gateway, mock_transport(build_request(gateway, order)))
