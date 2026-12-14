from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from unittest.mock import patch
from .models import PaymentMethod, SettingsAudit
from .services import available_methods

class SettingsTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(email='paymentadmin@example.com',password='StrongPass123!')
        self.url = reverse('payment_settings')
        self.data = {'code':'cod','enabled':'on','sort_order':30,'cod_fee':'0','cod_min':'0','cod_max':'5000','cod_pincodes':'629251'}
    def test_seed(self): self.assertEqual(PaymentMethod.objects.count(),3)
    def test_disabled(self): self.assertEqual(available_methods(),[])
    def test_guest(self): self.assertEqual(self.client.get(self.url).status_code,302)
    def test_customer(self):
        user=get_user_model().objects.create_user(email='buyer@example.com',password='StrongPass123!')
        self.client.force_login(user); self.assertEqual(self.client.get(self.url).status_code,403)
    def test_admin_page(self):
        self.client.force_login(self.admin); self.assertEqual(self.client.get(self.url).status_code,200)
    def test_enable_cod(self):
        self.client.force_login(self.admin); self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        self.assertTrue(PaymentMethod.objects.get(code='cod').enabled); self.assertEqual(SettingsAudit.objects.count(),1)
    def test_bad_pin(self):
        self.client.force_login(self.admin); self.data['cod_pincodes']='123'; self.assertEqual(self.client.post(self.url,self.data).status_code,400)
    def test_bad_amount(self):
        self.client.force_login(self.admin); self.data['cod_fee']='-1'; self.assertEqual(self.client.post(self.url,self.data).status_code,400)
    @patch('apps.payments.forms.credentials_ready',return_value=False)
    def test_missing_credentials(self,mock):
        self.client.force_login(self.admin); self.assertEqual(self.client.post(self.url,{'code':'cashfree','enabled':'on','mode':'test','sort_order':10}).status_code,400)
    def test_csrf(self):
        from django.test import Client
        client=Client(enforce_csrf_checks=True); client.force_login(self.admin); self.assertEqual(client.post(self.url,self.data).status_code,403)