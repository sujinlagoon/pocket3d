from decimal import Decimal
from types import SimpleNamespace as S
from django.test import TestCase
from .models import PaymentMethod
from .checkout_options import checkout_options

class CheckoutOptionsTests(TestCase):
    def setUp(self):
        self.summary = S(total=Decimal('50'), cart_summary=S(lines=[S(item=S(product=S(fulfillment_type='ready_stock')))]))
        self.address = S(postal_code='629251')
    def test_disabled(self):
        self.assertEqual(checkout_options(self.summary,self.address),[])
    def test_cod_fee(self):
        PaymentMethod.objects.filter(code='cod').update(enabled=True,cod_fee=10)
        self.assertEqual(checkout_options(self.summary,self.address)[0]['total'],Decimal('60'))
    def test_pin(self):
        PaymentMethod.objects.filter(code='cod').update(enabled=True,cod_pincodes='600001')
        self.assertEqual(checkout_options(self.summary,self.address),[])
    def test_made_to_order(self):
        PaymentMethod.objects.filter(code='cod').update(enabled=True)
        self.summary.cart_summary.lines[0].item.product.fulfillment_type='made_to_order'
        self.assertEqual(checkout_options(self.summary,self.address),[])
    def test_no_address(self):
        self.assertEqual(checkout_options(self.summary,None),[])
    def test_limit(self):
        PaymentMethod.objects.filter(code='cod').update(enabled=True,cod_max=40)
        self.assertEqual(checkout_options(self.summary,self.address),[])
