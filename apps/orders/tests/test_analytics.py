from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
class AnalyticsTests(TestCase):
    def setUp(self):
        self.url=reverse('dashboard:analytics')
    def test_guest(self):
        self.assertEqual(self.client.get(self.url).status_code,302)
    def test_customer(self):
        user=get_user_model().objects.create_user(email='analytics-customer@example.com',password='TestPass123!')
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code,403)
    def test_admin(self):
        user=get_user_model().objects.create_superuser(email='analytics-admin@example.com',password='TestPass123!')
        self.client.force_login(user)
        self.assertContains(self.client.get(self.url),'Business analytics')
        self.assertEqual(self.client.get(self.url,{'export':'csv'}).status_code,200)
        self.assertEqual(self.client.get(self.url,{'start':'bad'}).status_code,400)

from io import BytesIO
from openpyxl import load_workbook
from django.test import override_settings
from .test_orders import Fixtures

@override_settings(CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class AdvancedAnalyticsTests(Fixtures,TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o=self.order()
        self.admin=get_user_model().objects.create_superuser(email='advanced@example.com',password='TestPass123!')
        self.client.force_login(self.admin); self.url=reverse('dashboard:analytics')
    def test_paid_value(self):
        self.o.status='confirmed'; self.o.payment_status='paid'; self.o.inventory_status='committed'; self.o.save()
        response=self.client.get(self.url,{'period':'today'})
        self.assertEqual(response.context['revenue'],self.o.total)
        self.assertEqual(response.context['missing'],1)
    def test_pending_excluded(self):
        self.assertEqual(self.client.get(self.url).context['revenue'],0)
    def test_xlsx(self):
        response=self.client.get(self.url,{'export':'xlsx'})
        wb=load_workbook(BytesIO(response.content)); self.assertEqual(wb['Orders']['A2'].value,self.o.order_number)
        self.assertEqual(wb['Current inventory']['C2'].value,19)
    def test_inventory_variant(self):
        from apps.catalog.models import ProductVariant
        ProductVariant.objects.create(product=self.product,sku='VAR-1',color='Black',stock_quantity=2)
        rows=self.client.get(self.url).context['inventory']
        self.assertEqual([(r['sku'],r['quantity'],r['state']) for r in rows],[('VAR-1',2,'Low stock')])

    def test_local_day_boundaries(self):
        from datetime import datetime, timedelta, time
        from django.utils import timezone
        from apps.orders.models import Order
        with timezone.override('Asia/Kolkata'):
            day = timezone.localdate()
            lower = timezone.make_aware(datetime.combine(day, time.min))
            upper = lower + timedelta(days=1)
            for stamp, expected in [(lower-timedelta(seconds=1),0),(lower,self.o.total),(upper-timedelta(seconds=1),self.o.total),(upper,0)]:
                Order.objects.filter(pk=self.o.pk).update(created_at=stamp,status='confirmed',payment_status='paid',inventory_status='committed')
                response = self.client.get(self.url,{'start':day.isoformat(),'end':day.isoformat()})
                self.assertEqual(response.context['revenue'],expected)
                self.assertEqual(sum(row['amount'] for row in response.context['daily']),expected)
