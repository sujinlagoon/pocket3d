from django.test import TestCase
from django.urls import reverse
from .test_orders import Fixtures

class CustomerOrderTests(Fixtures, TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o = self.order()
        self.client.force_login(self.user)
    def test_list(self):
        self.assertContains(self.client.get(reverse('orders:list')), 'Order #'+str(self.o.pk))
    def test_detail(self):
        self.assertContains(self.client.get(reverse('orders:detail', args=[self.o.pk])), self.product.name)
    def test_other_customer(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('orders:detail', args=[self.o.pk])).status_code,404)
        self.assertNotContains(self.client.get(reverse('orders:list')), 'Order #'+str(self.o.pk))
    def test_guest(self):
        self.client.logout(); self.assertEqual(self.client.get(reverse('orders:list')).status_code,302)
    def test_read_only(self):
        self.assertEqual(self.client.post(reverse('orders:detail', args=[self.o.pk])).status_code,405)
    def test_dashboard_link(self):
        self.assertContains(self.client.get(reverse('customer:dashboard')), reverse('orders:list'))
