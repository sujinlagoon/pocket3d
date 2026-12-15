from django.core.paginator import Paginator
from django.shortcuts import render, get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from apps.accounts.customer_decorators import customer_required
from .models import Order
from . import cancellation
from apps.payments.refunds import approved
from apps.reviews.selectors import get_customer_reviews_by_product_ids
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

@never_cache
@customer_required
@require_safe
def order_list(request):
    qs = Order.objects.filter(user=request.user).order_by('-created_at', '-pk')
    return render(request, 'storefront/orders/list.html', {'page': Paginator(qs, 10).get_page(request.GET.get('page'))})

@never_cache
@customer_required
@require_safe
def order_detail(request, pk):
    order = get_object_or_404(Order.objects.filter(user=request.user).prefetch_related('items__product'), pk=pk)
    stages = ['confirmed', 'processing', 'shipped', 'delivered']
    progress = [(s.title(), order.status in stages and stages.index(s) <= stages.index(order.status)) for s in stages]
    order_items = list(order.items.all())
    review_map = {}
    if order.status == 'delivered':
        review_map = get_customer_reviews_by_product_ids(
            request.user,
            [item.product_id for item in order_items],
        )
    for item in order_items:
        item.customer_review = review_map.get(item.product_id)
    return render(request, 'storefront/orders/detail.html', {'order': order, 'order_items': order_items, 'progress': progress, 'cancel_eligible': cancellation.eligible(order), 'cancel_pending': cancellation.pending(order), 'refund_started': approved(order), 'refund_tracking': __import__('apps.payments.refund_tracking', fromlist=['tracking']).tracking(order)})


@never_cache
@customer_required
@require_POST
def cancel_request(request, pk):
    get_object_or_404(Order, pk=pk, user=request.user)
    try:
        cancellation.request_cancellation(pk, request.user, request.POST.get('reason', ''))
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, 'Cancellation requested.')
    return redirect('orders:detail', pk=pk)
