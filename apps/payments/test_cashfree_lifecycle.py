from django.test import SimpleTestCase, RequestFactory, override_settings
from unittest.mock import patch
from apps.payments.cashfree_lifecycle import signature_valid, webhook
import hmac, hashlib, base64

class CashfreeLifecycleTests(SimpleTestCase):
    def test_signature(self):
        raw=b'{"data":{}}'; ts='123'; secret='test-secret'
        sig=base64.b64encode(hmac.new(secret.encode(),ts.encode()+raw,hashlib.sha256).digest()).decode()
        self.assertTrue(signature_valid(raw,ts,sig,secret))
        self.assertFalse(signature_valid(raw+b' ',ts,sig,secret))
    @override_settings(DEBUG=True)
    def test_unsigned_webhook(self):
        request=RequestFactory().post('/checkout/webhooks/cashfree/',data='{}',content_type='application/json')
        with patch('apps.payments.cashfree_lifecycle.config',return_value='secret'):
            self.assertEqual(webhook(request).status_code,403)
    @override_settings(DEBUG=False)
    def test_production_blocked(self):
        request=RequestFactory().post('/checkout/webhooks/cashfree/',data='{}',content_type='application/json')
        self.assertEqual(webhook(request).status_code,404)
