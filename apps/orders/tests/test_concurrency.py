from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from django.db import close_old_connections, connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.orders.exceptions import OrderError
from .test_orders import Fixtures, User
@override_settings(CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class ConcurrentOrderTests(Fixtures,TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_last_item(self):
        self.setup_data(); self.product.stock_quantity=1; self.product.save(); self.add()
        address=CustomerAddress.objects.create(user=self.other,full_name='Other Customer',phone_number='9876543210',address_line_1='12 Main Road',city='Colachel',state='TN',postal_code='629251')
        cart=Cart.objects.create(user=self.other); add_to_cart(cart=cart,product_id=self.product.pk,quantity=1)
        barrier=Barrier(2)
        def worker(pair):
            close_old_connections()
            try:
                user=User.objects.get(pk=pair[0]); barrier.wait(timeout=10)
                try:
                    create_order(user=user,address_id=pair[1],idempotency_key=uuid4()); return 'success'
                except OrderError: return 'rejected'
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(worker,pair) for pair in [(self.user.pk,self.address.pk),(self.other.pk,address.pk)]]
            results=[f.result(timeout=60) for f in futures]
        self.assertCountEqual(results,['success','rejected']); self.assertEqual(self.stock(),0); self.assertEqual(Order.objects.count(),1)
