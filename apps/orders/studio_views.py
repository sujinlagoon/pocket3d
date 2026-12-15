from functools import wraps
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe, require_POST
from .models import Order, OrderActivity
from .constants import OrderStatus, PaymentStatus
from . import cancellation, shipping
from apps.payments import refunds
from apps.payments.gateways.cashfree_checkout import GatewayError
from django.core.exceptions import ValidationError

NEXT = {'confirmed':'processing','processing':'shipped','shipped':'delivered'}

def permitted(user, change=False):
    return user.is_authenticated and user.is_active and user.is_staff and user.has_perm('orders.change_order' if change else 'orders.view_order')

def access(change=False):
    def decorate(view):
        @wraps(view)
        def wrapped(request,*args,**kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path(), '/studio/login/')
            if not permitted(request.user,change):
                raise PermissionDenied
            return view(request,*args,**kwargs)
        return wrapped
    return decorate

@never_cache
@access()
@require_safe
def order_list(request):
    qs = Order.objects.all()
    stats = qs.aggregate(total_orders=Count('pk'), confirmed=Count('pk',filter=Q(status='confirmed')), processing=Count('pk',filter=Q(status='processing')), delivered=Count('pk',filter=Q(status='delivered')), pending=Count('pk',filter=Q(status='pending_payment')), paid=Sum('total',filter=Q(payment_status='paid')), cod_due=Sum('total',filter=Q(payment_method='cod',payment_status='pending',status__in=['confirmed','processing','shipped','delivered'])))
    q=request.GET.get('q','').strip()[:150]
    status=request.GET.get('status',''); payment=request.GET.get('payment',''); method=request.GET.get('method',''); sort=request.GET.get('sort','newest')
    if q: qs=qs.filter(Q(order_number__icontains=q)|Q(customer_email__icontains=q)|Q(shipping_full_name__icontains=q)|Q(shipping_phone_number__icontains=q))
    if status in OrderStatus.values: qs=qs.filter(status=status)
    if payment in PaymentStatus.values: qs=qs.filter(payment_status=payment)
    if method in ('cod','cashfree','razorpay'): qs=qs.filter(payment_method=method)
    qs=qs.order_by(*{'oldest':['created_at','pk'],'highest':['-total','-pk']}.get(sort,['-created_at','-pk']))
    page=Paginator(qs,20).get_page(request.GET.get('page'))
    query=request.GET.copy(); query.pop('page',None)
    return render(request,'dashboard/orders/list.html',dict(page=page,stats=stats,q=q,status=status,payment=payment,method=method,sort=sort,statuses=OrderStatus.choices,payments=PaymentStatus.choices,query=query.urlencode()))

@never_cache
@access()
@require_safe
def order_detail(request,pk):
    order=get_object_or_404(Order.objects.prefetch_related('items','payment_attempts','studio_activity__actor'),pk=pk)
    return render(request,'dashboard/orders/detail.html',dict(order=order,next_status=None if cancellation.pending(order) else NEXT.get(order.status),cancel_pending=cancellation.pending(order),refund_started=refunds.approved(order),can_change=permitted(request.user,True)))

@never_cache
@access(True)
@require_POST
@transaction.atomic
def order_action(request,pk):
    order=get_object_or_404(Order.objects.select_for_update(),pk=pk)
    action=request.POST.get('action'); expected=request.POST.get('expected')
    if action in ('cancel_approve', 'cancel_reject'):
        try:
            cancellation.decide(order, request.user, action == 'cancel_approve')
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            messages.success(request, 'Cancellation request resolved.')
        return redirect('studio_orders:detail', pk=pk)
    if action=='advance' and not cancellation.pending(order) and expected==order.status and order.status in NEXT and order.inventory_status=='committed' and (order.payment_status=='paid' or order.payment_method=='cod'):
        before=order.status; after=NEXT[before]
        if after == 'shipped' and not shipping.record_dispatch(order, request.POST):
            messages.error(request, 'Enter courier, AWB and an optional valid HTTPS tracking URL.')
            return redirect('studio_orders:detail',pk=pk)
        order.status=after; field='status' 
    elif action=='receive_cod' and expected=='pending' and order.payment_method=='cod' and order.payment_status=='pending' and order.inventory_status=='committed' and order.status in ('shipped','delivered'):
        before=order.payment_status; after='paid'; order.payment_status=after; field='payment_status'
    else:
        messages.error(request,'Action unavailable or order already changed.'); return redirect('studio_orders:detail',pk=pk)
    order.save(update_fields=[field,'updated_at'])
    OrderActivity.objects.create(order=order,actor=request.user,action=action,before=before,after=after)
    if action == 'advance':
        from apps.notifications.events import notify_order_status
        shipment = getattr(order, 'shipment', None) if after == 'shipped' else None
        notify_order_status(order, shipment=shipment)
    messages.success(request,'Order updated.')
    return redirect('studio_orders:detail',pk=pk)
