from datetime import timedelta
from decimal import Decimal
from io import StringIO
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.catalog.models import Product, ProductVariant
from apps.cart.services import add_to_cart
from apps.orders.models import Order
from apps.orders.services import cancel_order, expire_order
from apps.orders.exceptions import InvalidOrderCartError
from .test_orders import Fixtures
@override_settings(CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class InventoryTests(Fixtures,TestCase):
    def setUp(self): self.setup_data()
    def cancel(self,o): return cancel_order(user=self.user,order_id=o.pk)
    def expired(self,o): Order.objects.filter(pk=o.pk).update(expires_at=timezone.now()-timedelta(minutes=1))
    def test_reserve(self):
        self.add(3); o=self.order(); self.assertEqual(self.stock(),17); self.assertEqual(o.items.get().reserved_quantity,3)
    def test_cancel(self):
        self.add(3); o=self.cancel(self.order()); self.assertEqual(self.stock(),20); self.assertEqual(o.inventory_status,'released')
    def test_repeat_cancel(self):
        self.add(3); o=self.order(); self.cancel(o); self.cancel(o); self.assertEqual(self.stock(),20)
    def test_expire(self):
        self.add(3); o=self.order(); self.expired(o); self.assertTrue(expire_order(order_id=o.pk)); self.assertEqual(self.stock(),20)
    def test_repeat_expire(self):
        self.add(3); o=self.order(); self.expired(o); self.assertTrue(expire_order(order_id=o.pk)); self.assertFalse(expire_order(order_id=o.pk)); self.assertEqual(self.stock(),20)
    def test_unexpired(self):
        self.add(3); o=self.order(); self.assertFalse(expire_order(order_id=o.pk)); self.assertEqual(self.stock(),17)
    def test_made_to_order(self):
        self.product.fulfillment_type='made_to_order'; self.product.stock_quantity=0; self.product.save(); self.add(5); o=self.order(); self.assertEqual(o.items.get().reserved_quantity,0); self.cancel(o); self.assertEqual(self.stock(),0)
    def test_variant(self):
        v=ProductVariant.objects.create(product=self.product,sku='VAR-1',color='Black',size='Large',material='pla',stock_quantity=5,price_override=Decimal('599')); self.add(2,v.pk); o=self.order(); v.refresh_from_db(); self.assertEqual(v.stock_quantity,3); self.assertEqual(self.stock(),20); self.assertEqual(o.items.get().unit_price,599); self.cancel(o); v.refresh_from_db(); self.assertEqual(v.stock_quantity,5)
    def test_insufficient(self):
        self.add(5); self.product.stock_quantity=2; self.product.save()
        with self.assertRaises(InvalidOrderCartError): self.order()
        self.assertEqual(self.stock(),2); self.assertFalse(Order.objects.exists())
    def test_rollback(self):
        self.add(3); p=Product.objects.create(category=self.category,name='Second',slug='second',sku='ORD-2',price=299,stock_quantity=5,status='active',fulfillment_type='ready_stock'); add_to_cart(cart=self.cart,product_id=p.pk,quantity=2); p.stock_quantity=0; p.save()
        with self.assertRaises(InvalidOrderCartError): self.order()
        self.assertEqual(self.stock(),20); self.assertFalse(Order.objects.exists())
    def test_command(self):
        self.add(3); o=self.order(); self.expired(o); out=StringIO(); call_command('expire_orders',stdout=out); self.assertIn('Expired orders: 1',out.getvalue()); self.assertEqual(self.stock(),20)
