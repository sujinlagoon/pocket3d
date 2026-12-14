from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from .studio_views import access
from .models import Order
from apps.payments.refund_tracking import tracking

@never_cache
@access()
@require_safe
def refund_list(request):
    qs = Order.objects.filter(payment_method='cashfree',studio_activity__action='refund_start').distinct().order_by('-pk')
    q = request.GET.get('q','').strip()[:150]
    if q:
        qs = qs.filter(Q(order_number__icontains=q)|Q(customer_email__icontains=q))
    state = request.GET.get('state','')
    if state == 'success': qs = qs.filter(payment_status='refunded')
    elif state == 'open': qs = qs.exclude(payment_status='refunded')
    page = Paginator(qs,20).get_page(request.GET.get('page'))
    rows = [(order,tracking(order)) for order in page]
    return render(request,'dashboard/orders/refunds.html',dict(page=page,rows=rows,q=q,state=state))
