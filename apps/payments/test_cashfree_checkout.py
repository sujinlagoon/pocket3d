from decimal import Decimal
from types import SimpleNamespace
from django.test import SimpleTestCase
from apps.payments.gateways.cashfree_checkout import validate, GatewayError
class CashfreeCheckoutTests(SimpleTestCase):
    def test_match(self):
        self.assertEqual(validate({'order_id':'abc','order_currency':'INR','order_amount':50},SimpleNamespace(total=Decimal('50')),'abc')['order_id'],'abc')
    def test_wrong_amount(self):
        with self.assertRaises(GatewayError): validate({'order_id':'abc','order_currency':'INR','order_amount':1},SimpleNamespace(total=Decimal('50')),'abc')
    def test_wrong_order(self):
        with self.assertRaises(GatewayError): validate({'order_id':'other','order_currency':'INR','order_amount':50},SimpleNamespace(total=Decimal('50')),'abc')



from unittest.mock import patch, Mock
from django.test import RequestFactory, override_settings
from apps.checkout import cashfree_views

class CashfreeAutomaticFlowTests(SimpleTestCase):
    @override_settings(DEBUG=True)
    def test_initial_session_automatically_prepares_payment(self):
        request=RequestFactory().get('/checkout/cashfree/example/')
        request.user=SimpleNamespace(pk=1,is_authenticated=True,is_active=True,is_staff=False,is_superuser=False,role='customer')
        order=SimpleNamespace(status='pending_payment')
        with patch.object(cashfree_views,'get_object_or_404',return_value=order), patch.object(cashfree_views.PaymentAttempt.objects,'filter') as query, patch.object(cashfree_views,'render',return_value=Mock()) as render:
            query.return_value.first.return_value=None
            # Bypass decorators: this tests the view's automatic action selection.
            view=cashfree_views.session
            while hasattr(view,'__wrapped__'): view=view.__wrapped__
            view(request,'example')
            self.assertEqual(render.call_args.args[2]['auto_action'],'pay')
            query.return_value.first.return_value=object()
            view(request,'example')
            self.assertEqual(render.call_args.args[2]['auto_action'],'status')
            order.status='confirmed'
            view(request,'example')
            self.assertEqual(render.call_args.args[2]['auto_action'],'')
