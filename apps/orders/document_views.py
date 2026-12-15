from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.accounts.customer_decorators import customer_required

from .invoice_service import issue_tax_invoice_for_order
from .models import CreditNote, Order, OrderInvoice
from .studio_views import access


def eligible(order):
    return (
        order.status in ("confirmed", "processing", "shipped", "delivered")
        and order.inventory_status == "committed"
        and (
            order.payment_status == "paid"
            or (order.payment_method == "cod" and order.payment_status == "pending")
        )
    )


def document(request, pk, packing=False, studio=False, pdf=False):
    qs = Order.objects.prefetch_related("items").select_related("invoice", "credit_note")
    if not studio:
        qs = qs.filter(user=request.user)
    order = get_object_or_404(qs, pk=pk)

    doc_mode = request.GET.get("doc", "")
    invoice = None
    credit_note = None

    if packing:
        if not eligible(order):
            raise Http404
    elif doc_mode == "credit_note":
        credit_note = CreditNote.objects.select_related("invoice").filter(order=order).first()
        if credit_note is None:
            raise Http404
        invoice = credit_note.invoice
    else:
        invoice = OrderInvoice.objects.filter(order=order).first()
        if eligible(order):
            if invoice is None and order.tax_enabled:
                invoice = issue_tax_invoice_for_order(order)
        elif invoice is None:
            raise Http404
        credit_note = CreditNote.objects.filter(order=order).first()

    context = {
        "order": order,
        "packing": packing,
        "studio": studio,
        "invoice": invoice,
        "credit_note": credit_note if doc_mode == "credit_note" else None,
        "linked_credit_note": credit_note,
    }
    if pdf:
        from .document_pdf import make_pdf

        response = HttpResponse(
            make_pdf(
                order,
                packing=packing,
                invoice=invoice,
                credit_note=context["credit_note"],
            ),
            content_type="application/pdf",
        )
        prefix = (
            "packing"
            if packing
            else "credit-note"
            if context["credit_note"]
            else "invoice"
            if invoice
            else "order"
        )
        response["Content-Disposition"] = f'attachment; filename="pocket3d-{prefix}-{order.pk}.pdf"'
        return response
    return render(request, "orders/document.html", context)


@never_cache
@customer_required
@require_safe
def customer_document(request, pk):
    return document(request, pk, pdf=request.GET.get("format") == "pdf")


@never_cache
@access()
@require_safe
def studio_document(request, pk):
    return document(request, pk, studio=True, pdf=request.GET.get("format") == "pdf")


@never_cache
@access()
@require_safe
def packing_document(request, pk):
    return document(request, pk, packing=True, studio=True, pdf=request.GET.get("format") == "pdf")
