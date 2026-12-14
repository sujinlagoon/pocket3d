from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from apps.orders.models import OrderActivity
from .test_orders import Fixtures

@override_settings(CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class StudioTests(Fixtures,TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o=self.order()
        self.admin=get_user_model().objects.create_superuser(email='studio@example.com',password='TestOnly!123456')
        self.client.force_login(self.admin)
        self.url=reverse('studio_orders:action',args=[self.o.pk])
    def test_list(self):
        self.assertContains(self.client.get(reverse('studio_orders:list')),self.o.customer_email)
    def test_detail(self):
        self.assertContains(self.client.get(reverse('studio_orders:detail',args=[self.o.pk])),self.product.name)
    def test_customer_denied(self):
        self.client.force_login(self.user); self.assertEqual(self.client.get(reverse('studio_orders:list')).status_code,403)
    def test_guest(self):
        self.client.logout(); self.assertEqual(self.client.get(reverse('studio_orders:list')).status_code,302)
    def test_get_action(self):
        self.assertEqual(self.client.get(self.url).status_code,405)
    def test_csrf(self):
        c=Client(enforce_csrf_checks=True); c.force_login(self.admin); self.assertEqual(c.post(self.url,{'action':'advance'}).status_code,403)
    def test_pending_blocked(self):
        self.client.post(self.url,{'action':'advance','expected':'pending_payment'}); self.o.refresh_from_db(); self.assertEqual(self.o.status,'pending_payment'); self.assertFalse(OrderActivity.objects.exists())
    def test_transition_duplicate(self):
        self.o.status='confirmed'; self.o.payment_status='paid'; self.o.inventory_status='committed'; self.o.save()
        for _ in range(2): self.client.post(self.url,{'action':'advance','expected':'confirmed'})
        self.o.refresh_from_db(); self.assertEqual(self.o.status,'processing'); self.assertEqual(OrderActivity.objects.count(),1); self.assertEqual(self.stock(),19)
    def test_cod_received(self):
        self.o.status='shipped'; self.o.payment_method='cod'; self.o.inventory_status='committed'; self.o.save()
        for _ in range(2): self.client.post(self.url,{'action':'receive_cod','expected':'pending'})
        self.o.refresh_from_db(); self.assertEqual(self.o.payment_status,'paid'); self.assertEqual(OrderActivity.objects.count(),1)
    def test_online_manual_paid_blocked(self):
        self.o.payment_method='cashfree'; self.o.status='shipped'; self.o.inventory_status='committed'; self.o.save()
        self.client.post(self.url,{'action':'receive_cod','expected':'pending'}); self.o.refresh_from_db(); self.assertEqual(self.o.payment_status,'pending')
