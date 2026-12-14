from decimal import Decimal
from django.test import TestCase, override_settings
from apps.payments.models import PaymentMethod
from apps.orders.exceptions import OrderError
from .test_orders import Fixtures

@override_settings(CHECKOUT_CURRENCY='INR', CHECKOUT_STANDARD_SHIPPING='49.00', CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class CODTests(Fixtures, TestCase):
    def setUp(self):
        self.setup_data()
        self.add()
        PaymentMethod.objects.filter(code='cod').update(enabled=True,cod_fee=10)
        self.quote=[self.address.pk,[[self.product.pk,0,1,'349.00']],'408.00']
    def test_confirm(self):
        o=self.order(cod=True,quote=self.quote)
        self.assertEqual((o.status,o.payment_status,o.inventory_status),('confirmed','pending','committed'))
        self.assertEqual(o.total,Decimal('408'))
        self.assertEqual(self.stock(),19)
        self.assertFalse(self.cart.items.exists())
    def test_duplicate(self):
        a=self.order(cod=True,quote=self.quote)
        b=self.order(cod=True,quote=self.quote)
        self.assertEqual(a.pk,b.pk)
        self.assertEqual(self.stock(),19)
    def test_disabled(self):
        PaymentMethod.objects.filter(code='cod').update(enabled=False)
        with self.assertRaises(OrderError): self.order(cod=True,quote=self.quote)
        self.assertEqual(self.stock(),20)
    def test_changed_quote(self):
        with self.assertRaises(OrderError): self.order(cod=True,quote=[])
        self.assertEqual(self.stock(),20)
        self.assertTrue(self.cart.items.exists())
    def test_pin(self):
        PaymentMethod.objects.filter(code='cod').update(cod_pincodes='600001')
        with self.assertRaises(OrderError): self.order(cod=True,quote=self.quote)
        self.assertEqual(self.stock(),20)
