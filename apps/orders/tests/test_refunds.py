from unittest.mock import patch
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from uuid import uuid4
from apps.payments.models import PaymentAttempt
from apps.payments.refunds import identity, apply_result, GatewayError
from .test_orders import Fixtures

@override_settings(DEBUG=True,CHECKOUT_CURRENCY='INR',CHECKOUT_STANDARD_SHIPPING='49.00',CHECKOUT_FREE_SHIPPING_THRESHOLD='999.00')
class RefundTests(Fixtures,TestCase):
    def setUp(self):
        self.setup_data(); self.add(); self.o=self.order()
        self.o.status='confirmed'; self.o.payment_method='cashfree'; self.o.payment_status='paid'; self.o.inventory_status='committed'; self.o.save()
        PaymentAttempt.objects.create(order=self.o,gateway='cashfree',status='paid',amount=self.o.total,currency='INR',request_key=uuid4(),provider_order_id='p3d_'+uuid4().hex)
        self.admin=get_user_model().objects.create_superuser(email='refundadmin@example.com',password='TestOnly!123456')
        self.client.force_login(self.user)
        self.client.post(reverse('orders:cancel_request',args=[self.o.pk]),{'reason':'Changed mind'})
        self.client.force_login(self.admin)
        self.url=reverse('studio_orders:refund',args=[self.o.pk])
        pid,rid,_=identity(self.o)
        self.paid={'order_id':pid,'order_currency':'INR','order_amount':str(self.o.total),'order_status':'PAID'}
        self.result={'order_id':pid,'refund_id':rid,'refund_currency':'INR','refund_amount':str(self.o.total),'refund_status':'SUCCESS'}
    @patch('apps.payments.refunds.call')
    def test_success_once(self,call):
        call.side_effect=[self.paid,self.result,self.result]
        self.client.post(self.url,{'action':'start'})
        self.o.refresh_from_db(); self.assertEqual((self.o.status,self.o.payment_status,self.stock()),('cancelled','refunded',20))
        apply_result(self.o.pk,self.admin,self.result); self.assertEqual(self.stock(),20)
    @patch('apps.payments.refunds.call')
    def test_pending_and_mismatch(self,call):
        result=dict(self.result,refund_status='PENDING'); call.side_effect=[self.paid,result,result]
        self.client.post(self.url,{'action':'start'}); self.assertEqual(self.stock(),19)
        with self.assertRaises(GatewayError): apply_result(self.o.pk,self.admin,dict(self.result,refund_amount='0.01'))
        self.assertEqual(self.stock(),19)
    @patch('apps.payments.refunds.call')
    def test_customer_denied(self,call):
        self.client.force_login(self.user); self.assertEqual(self.client.post(self.url,{'action':'start'}).status_code,403); call.assert_not_called()
    @override_settings(DEBUG=False)
    @patch('apps.payments.refunds.call')
    def test_live_blocked(self,call):
        self.client.post(self.url,{'action':'start'}); call.assert_not_called()
