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
from apps.cms.selectors import get_checkout_legal_pages
from apps.cms.services import get_business_settings
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.orders.exceptions import OrderError
from apps.orders.services.inventory_service import release_order_inventory
from apps.payments.models import PaymentAttempt, PaymentMethod
from apps.payments.gateways.config import (
    active_gateway_mode,
    credentials_ready,
    gateway_runtime_allowed,
)
from apps.payments.gateways.cashfree_checkout import call, validate, GatewayError
from apps.payments.cod_service import money
from apps.payments.cashfree_lifecycle import apply_state
from .services import get_selected_address, build_checkout_summary

def _active_cashfree_method():
    return PaymentMethod.objects.filter(code='cashfree', enabled=True).first()


def enabled():
    method = _active_cashfree_method()
    if method is None:
        return False
    return gateway_runtime_allowed('cashfree', method.mode) and credentials_ready('cashfree', method.mode)

def token(request, address, summary):
    if not address or not enabled() or summary.total <= 0: return ''
    rows=sorted([[l.item.product_id,l.item.variant_id or 0,l.item.quantity,money(l.unit_price)] for l in summary.cart_summary.lines])
    quote = [address.pk,rows,money(summary.total)]
    if getattr(summary, 'coupon_code', ''):
        quote.append(summary.coupon_code)
    if getattr(summary, 'tax_enabled', False):
        quote.append(['tax', summary.tax_pricing_mode, money(summary.tax_amount)])
    return signing.dumps({'user':request.user.pk,'key':str(uuid4()),'quote':quote},salt='pocket3d.cashfree')

@never_cache
@customer_required
@require_POST
def start(request):
    try:
        biz = get_business_settings()
        if biz.require_legal_consent and get_checkout_legal_pages():
            if request.POST.get("accept_policies") != "on":
                messages.error(request, "Please accept the published legal policies before starting payment.")
                return redirect("checkout:detail")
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
    runtime_ok = gateway_runtime_allowed('cashfree', active_gateway_mode('cashfree', default='test'))
    auto_action = ('status' if attempt else 'pay') if order.status == 'pending_payment' and runtime_ok else ''
    return render(request,'storefront/checkout/cashfree.html',{'order':order,'auto_action':auto_action})

@never_cache
@customer_required
@require_POST
def connect(request,number):
    order=get_object_or_404(Order,user=request.user,order_number=number,payment_method='cashfree')
    try:
        method = _active_cashfree_method()
        mode = method.mode if method else active_gateway_mode('cashfree', default='test')
        if not gateway_runtime_allowed('cashfree', mode): raise GatewayError('Cashfree runtime disabled.')
        with transaction.atomic():
            order=Order.objects.select_for_update().get(pk=order.pk)
            if order.status!='pending_payment': return redirect('checkout:cashfree_session',number=number)
            attempt=PaymentAttempt.objects.filter(order=order,gateway='cashfree').first()
            if not attempt:
                if not enabled(): raise GatewayError('Cashfree checkout disabled.')
                pid = 'p3d_' + order.idempotency_key.hex
                if PaymentAttempt.objects.filter(gateway='cashfree', provider_order_id=pid).exclude(order=order).exists():
                    raise GatewayError('Duplicate provider order reference detected.')
                attempt=PaymentAttempt.objects.create(order=order,gateway='cashfree',request_key=uuid4(),amount=order.total,currency='INR',provider_order_id=pid)
        pid=attempt.provider_order_id
        action = request.POST.get('action')
        if action=='pay':
            if not enabled(): raise GatewayError('Cashfree checkout disabled.')
            if order.total <= 0: raise GatewayError('Zero-value payment sessions are not supported.')
            payload={'order_id':pid,'order_amount':float(order.total),'order_currency':'INR','customer_details':{'customer_id':str(order.user_id),'customer_phone':order.shipping_phone_number},'order_meta':{'return_url':request.build_absolute_uri(reverse('checkout:cashfree_session',args=[number]))}}
            result=validate(call('',payload,attempt.request_key,mode=mode),order,pid)
        else:
            result=validate(call('/'+pid,mode=mode),order,pid)
        state=result.get('order_status')
        order=apply_state(attempt.pk,result)
        sid=result.get('payment_session_id') if state=='ACTIVE' and enabled() and order.status=='pending_payment' else None
        if not isinstance(sid,str): sid=None
        return render(request,'storefront/checkout/cashfree.html',{'order':order,'session_id':sid,'gateway_state':state,'auto_open':bool(sid and action=='pay')})
    except GatewayError as exc:
        return render(request,'storefront/checkout/cashfree.html',{'order':order,'error':str(exc)})

