from django.test import SimpleTestCase, override_settings
from django.urls import reverse

class RefundWebhookTests(SimpleTestCase):
    @override_settings(DEBUG=True)
    def test_unsigned(self):
        self.assertEqual(self.client.post(reverse('checkout:cashfree_refund_webhook'),data='{}',content_type='application/json').status_code,403)
    @override_settings(DEBUG=False)
    def test_live_blocked(self):
        self.assertEqual(self.client.post(reverse('checkout:cashfree_refund_webhook'),data='{}',content_type='application/json').status_code,404)
