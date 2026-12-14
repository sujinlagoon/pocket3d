from uuid import uuid4
from unittest.mock import patch
from django.test import TestCase, override_settings
from apps.orders.tests.test_orders import Fixtures
from apps.payments.models import PaymentAttempt, PaymentMethod
from apps.payments.online_models import CheckoutCartSnapshot, GatewayObservation
from apps.payments.cashfree_lifecycle import apply_state
from apps.payments.gateways.cashfree_checkout import GatewayError

@override_settings(CHECKOUT_CURRENCY='INR', CHECKOUT_STANDARD_SHIPPING='49.00', CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class CashfreeCleanupTests(Fixtures, TestCase):
    def setUp(self):
        self.setup_data()
        self.line = self.add()
        PaymentMethod.objects.filter(code='cashfree').update(enabled=True,mode='test')
        with patch('apps.payments.gateways.config.credentials_ready',return_value=True):
            self.o = self.order(cashfree=True,quote=[self.address.pk,[[self.product.pk,0,1,'349.00']],'398.00'])
        self.attempt = PaymentAttempt.objects.create(order=self.o,gateway='cashfree',request_key=uuid4(),amount=self.o.total,provider_order_id='p3d_'+self.key.hex)
        self.result = {'order_id':self.attempt.provider_order_id,'order_currency':'INR','order_amount':'398.00','order_status':'PAID'}
    def test_paid_cleanup_and_duplicate(self):
        apply_state(self.attempt.pk,self.result)
        self.assertFalse(self.cart.items.exists())
        self.assertEqual(self.stock(),19)
        self.add()
        apply_state(self.attempt.pk,self.result)
        self.assertEqual(self.cart.items.count(),1)
        self.assertEqual(GatewayObservation.objects.filter(attempt=self.attempt).count(),1)
    def test_edited_line_preserved(self):
        self.add()
        apply_state(self.attempt.pk,self.result)
        self.assertEqual(self.cart.items.get().quantity,2)
    def test_legacy_order_preserved(self):
        CheckoutCartSnapshot.objects.filter(order=self.o).delete()
        apply_state(self.attempt.pk,self.result)
        self.assertTrue(self.cart.items.exists())
    def test_wrong_amount(self):
        with self.assertRaises(GatewayError):
            apply_state(self.attempt.pk,dict(self.result,order_amount='1.00'))
        self.assertTrue(self.cart.items.exists())
        self.o.refresh_from_db()
        self.assertEqual(self.o.payment_status,'pending')
    def test_expired_retains_cart(self):
        apply_state(self.attempt.pk,dict(self.result,order_status='EXPIRED'))
        self.assertTrue(self.cart.items.exists())
        self.assertEqual(self.stock(),20)
    def test_active_retains_cart(self):
        apply_state(self.attempt.pk,dict(self.result,order_status='ACTIVE',payment_session_id='test'))
        self.assertTrue(self.cart.items.exists())
        self.assertEqual(self.stock(),19)
