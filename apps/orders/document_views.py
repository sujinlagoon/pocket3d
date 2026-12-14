from django.shortcuts import get_object_or_404, render
from django.http import Http404, HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from apps.accounts.customer_decorators import customer_required
from .studio_views import access
from .models import Order


def eligible(order):
    return order.status in ('confirmed', 'processing', 'shipped', 'delivered') and order.inventory_status == 'committed' and (order.payment_status == 'paid' or (order.payment_method == 'cod' and order.payment_status == 'pending'))


def document(request, pk, packing=False, studio=False, pdf=False):
    qs = Order.objects.prefetch_related('items')
    if not studio:
        qs = qs.filter(user=request.user)
    order = get_object_or_404(qs, pk=pk)
    if not eligible(order):
        raise Http404
    context = {'order': order, 'packing': packing, 'studio': studio}
    if pdf:
        from .document_pdf import make_pdf
        response = HttpResponse(make_pdf(order, packing), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="pocket3d-{ "packing" if packing else "order" }-{order.pk}.pdf"'
        return response
    return render(request, 'orders/document.html', context)

@never_cache
@customer_required
@require_safe
def customer_document(request, pk):
    return document(request, pk, pdf=request.GET.get('format') == 'pdf')

@never_cache
@access()
@require_safe
def studio_document(request, pk):
    return document(request, pk, studio=True, pdf=request.GET.get('format') == 'pdf')

@never_cache
@access()
@require_safe
def packing_document(request, pk):
    return document(request, pk, packing=True, studio=True, pdf=request.GET.get('format') == 'pdf')
