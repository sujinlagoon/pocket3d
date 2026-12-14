from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from .test_orders import Fixtures
from apps.orders.models import Order

class DocumentTests(Fixtures, TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o=self.order()
        self.admin=get_user_model().objects.create_superuser(email='docs-admin@example.com',password='TestOnly!123456')
        self.url=reverse('orders:document',args=[self.o.pk])
        self.client.force_login(self.user)
    def confirm(self):
        Order.objects.filter(pk=self.o.pk).update(status='confirmed',payment_status='paid',inventory_status='committed')
    def test_pending(self):
        self.assertEqual(self.client.get(self.url).status_code,404)
    def test_owner(self):
        self.confirm(); self.assertContains(self.client.get(self.url),'Planter')
    def test_other(self):
        self.confirm(); self.client.force_login(self.other); self.assertEqual(self.client.get(self.url).status_code,404)
    def test_pdf(self):
        self.confirm(); r=self.client.get(self.url+'?format=pdf'); self.assertEqual(r.status_code,200); self.assertTrue(r.content.startswith(b'%PDF'))
    def test_packing(self):
        self.confirm(); self.client.force_login(self.admin); self.assertContains(self.client.get(reverse('studio_orders:packing',args=[self.o.pk])),'Packing slip')
    def test_packing_denied(self):
        self.confirm(); self.assertEqual(self.client.get(reverse('studio_orders:packing',args=[self.o.pk])).status_code,403)
    def test_detail_link(self):
        self.confirm(); self.assertContains(self.client.get(reverse('orders:detail',args=[self.o.pk])),self.url)
