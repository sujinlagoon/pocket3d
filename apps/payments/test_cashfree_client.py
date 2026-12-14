from unittest.mock import patch, MagicMock
from django.test import SimpleTestCase
from urllib.error import HTTPError
from .gateways.cashfree_client import probe_credentials, CashfreeError

class CashfreeClientTests(SimpleTestCase):
    @patch('apps.payments.gateways.cashfree_client.config', return_value='')
    def test_missing(self, config):
        with self.assertRaises(CashfreeError): probe_credentials()
    @patch('apps.payments.gateways.cashfree_client.config', return_value='test')
    @patch('apps.payments.gateways.cashfree_client.urlopen')
    def test_success(self, transport, config):
        transport.return_value.__enter__.return_value.status = 200
        self.assertTrue(probe_credentials())
        self.assertTrue(transport.call_args.args[0].full_url.startswith('https://sandbox.cashfree.com/'))
    @patch('apps.payments.gateways.cashfree_client.config', return_value='test')
    @patch('apps.payments.gateways.cashfree_client.urlopen', side_effect=HTTPError('',401,'',{},None))
    def test_rejected(self, transport, config):
        with self.assertRaises(CashfreeError): probe_credentials()
