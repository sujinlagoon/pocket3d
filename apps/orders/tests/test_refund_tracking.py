from django.test import SimpleTestCase
from django.urls import reverse, resolve
from apps.orders.refund_tracking_views import refund_list

class RefundTrackingTests(SimpleTestCase):
    def test_refund_list_route(self):
        self.assertEqual(resolve(reverse('studio_orders:refund_list')).func,refund_list)
    def test_guest_denied(self):
        self.assertEqual(self.client.get(reverse('studio_orders:refund_list')).status_code,302)
