from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from .test_orders import Fixtures

@override_settings(CHECKOUT_CURRENCY='INR', CHECKOUT_STANDARD_SHIPPING='49.00', CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class CancellationTests(Fixtures, TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o=self.order()
        self.o.status='confirmed'; self.o.payment_method='cod'; self.o.inventory_status='committed'; self.o.save()
        self.admin=get_user_model().objects.create_superuser(email='canceladmin@example.com',password='TestOnly!123456')
        self.url=reverse('orders:cancel_request',args=[self.o.pk]); self.action=reverse('studio_orders:action',args=[self.o.pk])
        self.client.force_login(self.user)
    def request_cancel(self):
        return self.client.post(self.url,{'reason':'Changed mind'})
    def test_approve_once(self):
        self.request_cancel(); self.client.force_login(self.admin)
        for _ in range(2): self.client.post(self.action,{'action':'cancel_approve'})
        self.o.refresh_from_db(); self.assertEqual((self.o.status,self.o.inventory_status,self.stock()),('cancelled','released',20))
    def test_reject(self):
        self.request_cancel(); self.client.force_login(self.admin); self.client.post(self.action,{'action':'cancel_reject'})
        self.o.refresh_from_db(); self.assertEqual((self.o.status,self.stock()),('confirmed',19))
    def test_other(self):
        self.client.force_login(self.other); self.assertEqual(self.request_cancel().status_code,404)
    def test_paid_blocked(self):
        self.o.payment_status='paid'; self.o.save(); self.request_cancel(); self.assertFalse(self.o.studio_activity.exists())
    def test_duplicate(self):
        self.request_cancel(); self.request_cancel(); self.assertEqual(self.o.studio_activity.count(),1)
    def test_advance_blocked(self):
        self.request_cancel(); self.client.force_login(self.admin); self.client.post(self.action,{'action':'advance','expected':'confirmed'}); self.o.refresh_from_db(); self.assertEqual(self.o.status,'confirmed')
    def test_get(self):
        self.assertEqual(self.client.get(self.url).status_code,405)
