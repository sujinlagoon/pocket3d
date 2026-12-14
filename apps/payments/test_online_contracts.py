from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch
from django.test import SimpleTestCase
from .gateways.session_adapters import build_request, simulate_session, GatewayContractError
from .checkout_options import checkout_options

class OnlineContractTests(SimpleTestCase):
    def setUp(self):
        self.order = SimpleNamespace(total=Decimal('50.25'), currency='INR', order_number='P3D-test', user_id=1, shipping_phone_number='9876543210')
    def test_cashfree(self):
        transport = Mock(return_value={'order_id':'test', 'payment_session_id':'mock'})
        self.assertEqual(simulate_session('cashfree', self.order, transport)['payment_session_id'], 'mock')
        self.assertEqual(transport.call_args.args[0]['order_amount'], '50.25')
    def test_razorpay(self):
        transport = Mock(return_value={'id':'order_mock'})
        self.assertEqual(simulate_session('razorpay', self.order, transport)['id'], 'order_mock')
        self.assertEqual(transport.call_args.args[0]['amount'], 5025)
    def test_invalid_response(self):
        with self.assertRaises(GatewayContractError):
            simulate_session('cashfree', self.order, Mock(return_value={}))
    def test_invalid_amount(self):
        self.order.total = Decimal('0')
        with self.assertRaises(GatewayContractError):
            build_request('razorpay', self.order)
    def test_online_hidden(self):
        with patch('apps.payments.checkout_options.available_methods', return_value=[SimpleNamespace(code='cashfree'), SimpleNamespace(code='razorpay')]):
            self.assertEqual(checkout_options(None, object()), [])
