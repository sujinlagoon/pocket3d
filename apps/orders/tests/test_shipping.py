from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from apps.orders.models import Shipment
from .test_orders import Fixtures

@override_settings(CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class ShippingTests(Fixtures, TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o=self.order()
        self.o.status='processing'; self.o.payment_status='paid'; self.o.inventory_status='committed'; self.o.save()
        self.admin=get_user_model().objects.create_superuser(email='shipping@example.com',password='TestOnly!123456')
        self.client.force_login(self.admin)
        self.url=reverse('studio_orders:action',args=[self.o.pk])
        self.data={'action':'advance','expected':'processing','courier':'Test courier','awb':'AWB123','tracking_url':'https://example.com/track'}
    def test_dispatch_once(self):
        for _ in range(2): self.client.post(self.url,self.data)
        self.o.refresh_from_db(); self.assertEqual(self.o.status,'shipped'); self.assertEqual(Shipment.objects.count(),1)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('orders:detail',args=[self.o.pk])),'AWB123')
    def test_missing_details(self):
        self.client.post(self.url,{'action':'advance','expected':'processing'})
        self.o.refresh_from_db(); self.assertEqual(self.o.status,'processing'); self.assertFalse(Shipment.objects.exists())
    def test_invalid_url(self):
        self.data['tracking_url']='javascript:alert(1)'; self.client.post(self.url,self.data)
        self.assertFalse(Shipment.objects.exists())
    def test_customer_denied(self):
        self.client.force_login(self.user); self.assertEqual(self.client.post(self.url,self.data).status_code,403)
        self.assertFalse(Shipment.objects.exists())
