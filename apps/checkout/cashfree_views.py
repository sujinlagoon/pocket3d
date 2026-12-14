from uuid import uuid4
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe
from django.contrib import messages
from apps.accounts.customer_decorators import customer_required
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.orders.exceptions import OrderError
from apps.orders.services.inventory_service import release_order_inventory
from apps.payments.models import PaymentAttempt, PaymentMethod
from apps.payments.gateways.config import credentials_ready
from apps.payments.gateways.cashfree_checkout import call, validate, GatewayError
from apps.payments.cod_service import money
from apps.payments.cashfree_lifecycle import apply_state
from .services import get_selected_address, build_checkout_summary

def enabled():
    return settings.DEBUG and PaymentMethod.objects.filter(code='cashfree',enabled=True,mode='test').exists() and credentials_ready('cashfree','test')

def token(request, address, summary):
    if not address or not enabled(): return ''
    rows=sorted([[l.item.product_id,l.item.variant_id or 0,l.item.quantity,money(l.unit_price)] for l in summary.cart_summary.lines])
    return signing.dumps({'user':request.user.pk,'key':str(uuid4()),'quote':[address.pk,rows,money(summary.total)]},salt='pocket3d.cashfree')

@never_cache
@customer_required
@require_POST
def start(request):
    try:
        if not enabled(): raise GatewayError('Sandbox disabled.')
        data=signing.loads(request.POST.get('token',''),salt='pocket3d.cashfree',max_age=900)
        if data['user']!=request.user.pk: raise signing.BadSignature()
        order=create_order(user=request.user,address_id=data['quote'][0],idempotency_key=data['key'],cashfree=True,quote=data['quote'])
        return redirect('checkout:cashfree_session',number=order.order_number)
    except (GatewayError, signing.BadSignature, OrderError):
        messages.error(request,'Unable to start sandbox checkout. Review your order or resume pending payment.')
        return redirect('checkout:detail')

@never_cache
@customer_required
@require_safe
def session(request,number):
    order=get_object_or_404(Order,user=request.user,order_number=number,payment_method='cashfree')
    attempt = PaymentAttempt.objects.filter(order=order, gateway='cashfree').first()
    auto_action = ('status' if attempt else 'pay') if order.status == 'pending_payment' and settings.DEBUG else ''
    return render(request,'storefront/checkout/cashfree.html',{'order':order,'auto_action':auto_action})

@never_cache
@customer_required
@require_POST
def connect(request,number):
    order=get_object_or_404(Order,user=request.user,order_number=number,payment_method='cashfree')
    try:
        if not settings.DEBUG: raise GatewayError('Sandbox only.')
        with transaction.atomic():
            order=Order.objects.select_for_update().get(pk=order.pk)
            if order.status!='pending_payment': return redirect('checkout:cashfree_session',number=number)
            attempt=PaymentAttempt.objects.filter(order=order,gateway='cashfree').first()
            if not attempt:
                if not enabled(): raise GatewayError('Sandbox disabled.')
                attempt=PaymentAttempt.objects.create(order=order,gateway='cashfree',request_key=uuid4(),amount=order.total,currency='INR',provider_order_id='p3d_'+order.idempotency_key.hex)
        pid=attempt.provider_order_id
        action = request.POST.get('action')
        if action=='pay':
            if not enabled(): raise GatewayError('Sandbox disabled.')
            payload={'order_id':pid,'order_amount':float(order.total),'order_currency':'INR','customer_details':{'customer_id':str(order.user_id),'customer_phone':order.shipping_phone_number},'order_meta':{'return_url':request.build_absolute_uri(reverse('checkout:cashfree_session',args=[number]))}}
            result=validate(call('',payload,attempt.request_key),order,pid)
        else:
            result=validate(call('/'+pid),order,pid)
        state=result.get('order_status')
        order=apply_state(attempt.pk,result)
        sid=result.get('payment_session_id') if state=='ACTIVE' and enabled() and order.status=='pending_payment' else None
        if not isinstance(sid,str): sid=None
        return render(request,'storefront/checkout/cashfree.html',{'order':order,'session_id':sid,'gateway_state':state,'auto_open':bool(sid and action=='pay')})
    except GatewayError as exc:
        return render(request,'storefront/checkout/cashfree.html',{'order':order,'error':str(exc)})

