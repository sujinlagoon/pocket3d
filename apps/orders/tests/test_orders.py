from decimal import Decimal
from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.db import IntegrityError, transaction
from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.models import Category, Product
from apps.wishlist.models import WishlistItem
from apps.orders.models import Order
from apps.orders.services import create_order, cancel_order, expire_order
from apps.orders.exceptions import InvalidOrderCartError, InvalidOrderAddressError, InvalidCustomerError, InvalidIdempotencyKeyError, PendingOrderExistsError, OrderNotFoundError, InvalidOrderStateError
from apps.orders.selectors import get_customer_orders, get_customer_order
User = get_user_model()

class Fixtures:
    def setup_data(self):
        self.user = User.objects.create_user(email='orders@example.com',password='TestOnly!123456',role='customer')
        self.other = User.objects.create_user(email='other@example.com',password='TestOnly!123456',role='customer')
        self.category = Category.objects.create(name='Orders',slug='orders')
        self.product = Product.objects.create(category=self.category,name='Planter',slug='planter',sku='ORD-1',price=Decimal('399'),offer_price=Decimal('349'),stock_quantity=20,status='active',fulfillment_type='ready_stock')
        self.address = CustomerAddress.objects.create(user=self.user,full_name='Test Customer',phone_number='9876543210',address_line_1='12 Main Road',city='Colachel',state='TN',postal_code='629251')
        self.cart = Cart.objects.create(user=self.user)
        self.key = uuid4()
    def add(self,quantity=1,variant_id=None):
        return add_to_cart(cart=self.cart,product_id=self.product.pk,quantity=quantity,variant_id=variant_id)
    def order(self,**kwargs):
        data = dict(user=self.user,address_id=self.address.pk,idempotency_key=self.key)
        data.update(kwargs)
        return create_order(**data)
    def stock(self):
        self.product.refresh_from_db()
        return self.product.stock_quantity

@override_settings(CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00',ORDER_RESERVATION_MINUTES=15)
class OrderTests(Fixtures,TestCase):
    def setUp(self):
        self.setup_data()
    def test_create_order(self):
        self.add(); o=self.order()
        self.assertEqual(o.items.count(),1)
        self.assertEqual(o.user,self.user)
    def test_initial_status(self):
        self.add(); o=self.order()
        self.assertEqual((o.status,o.payment_status,o.inventory_status),('pending_payment','pending','reserved'))
    def test_order_number(self):
        self.add(); self.assertTrue(self.order().order_number.startswith('P3D-'))
    def test_order_totals(self):
        self.add(2); o=self.order()
        self.assertEqual((o.subtotal,o.discount,o.merchandise_total,o.shipping_charge,o.total,o.item_count),(798,100,698,49,747,2))
    def test_free_shipping(self):
        self.add(3); self.assertEqual(self.order().total,1047)
    def test_address_snapshot(self):
        self.add(); o=self.order(); self.address.city='Nagercoil'; self.address.save(); o.refresh_from_db()
        self.assertEqual(o.shipping_city,'Colachel')
    def test_address_deletion(self):
        self.add(); o=self.order(); self.address.delete(); o.refresh_from_db(); self.assertEqual(o.shipping_postal_code,'629251')
    def test_product_snapshot(self):
        self.add(); o=self.order(); self.product.name='Changed'; self.product.save(); self.assertEqual(o.items.get().product_name,'Planter')
    def test_current_price(self):
        self.add(); self.product.offer_price=Decimal('299'); self.product.save(); self.assertEqual(self.order().items.get().unit_price,299)
    def test_empty_cart(self):
        with self.assertRaises(InvalidOrderCartError): self.order()
    def test_other_address(self):
        with self.assertRaises(InvalidOrderAddressError): self.order(user=self.other)
    def test_admin(self):
        admin=User.objects.create_superuser(email='admin@example.com',password='TestOnly!123456')
        with self.assertRaises(InvalidCustomerError): self.order(user=admin)
    def test_invalid_key(self):
        with self.assertRaises(InvalidIdempotencyKeyError): self.order(idempotency_key='invalid')
    def test_duplicate(self):
        self.add(2); self.assertEqual(self.order().pk,self.order().pk); self.assertEqual(self.stock(),18)
    def test_second_pending(self):
        self.add(); self.order()
        with self.assertRaises(PendingOrderExistsError): self.order(idempotency_key=uuid4())
    def test_cart_preserved(self):
        self.add(2); self.order(); self.assertEqual(self.cart.items.get().quantity,2)
    def test_expiration_window(self):
        self.add(); o=self.order(); self.assertGreater(o.expires_at-o.created_at,timedelta(minutes=14)); self.assertLessEqual(o.expires_at-o.created_at,timedelta(minutes=15))
    def test_archived(self):
        self.add(); self.product.status='archived'; self.product.save()
        with self.assertRaises(InvalidOrderCartError): self.order()
    def test_inactive_category(self):
        self.add(); self.category.is_active=False; self.category.save()
        with self.assertRaises(InvalidOrderCartError): self.order()
    def test_other_cancel(self):
        self.add(); o=self.order()
        with self.assertRaises(OrderNotFoundError): cancel_order(user=self.other,order_id=o.pk)
    def test_paid_cancel(self):
        self.add(); o=self.order(); Order.objects.filter(pk=o.pk).update(payment_status='paid')
        with self.assertRaises(InvalidOrderStateError): cancel_order(user=self.user,order_id=o.pk)
    def test_selector_ownership(self):
        self.add(); o=self.order(); self.assertEqual(get_customer_orders(self.user).count(),1); self.assertIsNone(get_customer_order(self.other,o.order_number))
    def test_total_constraint(self):
        self.add(); o=self.order()
        with self.assertRaises(IntegrityError), transaction.atomic(): Order.objects.filter(pk=o.pk).update(total=1)
    def test_key_constraint(self):
        self.add(); o=self.order(); o.pk=None; o.order_number='DUPLICATE'
        with self.assertRaises(IntegrityError), transaction.atomic(): o.save(force_insert=True)
    def check_counts(self,name):
        self.add(2); WishlistItem.objects.create(user=self.user,product=self.product); self.client.force_login(self.user)
        response=self.client.get(reverse(name)); self.assertEqual(response.status_code,200); self.assertEqual(response.context['cart_count'],2); self.assertEqual(response.context['wishlist_count'],1)
    def test_checkout_counts(self): self.check_counts('checkout:detail')
    def test_addresses_counts(self): self.check_counts('addresses:list')
    def test_wishlist_counts(self): self.check_counts('wishlist:detail')
