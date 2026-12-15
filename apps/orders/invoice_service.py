from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from apps.cms.services import get_business_settings

from .models import CreditNote, InvoiceSequence, Order, OrderInvoice


def current_financial_year(dt=None):
    local = timezone.localtime(dt or timezone.now()).date()
    start_year = local.year if local.month >= 4 else local.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def _ensure_sequence_row(fy, doc_type):
    if not InvoiceSequence.objects.filter(financial_year=fy, doc_type=doc_type).exists():
        try:
            with transaction.atomic():
                InvoiceSequence.objects.create(
                    financial_year=fy,
                    doc_type=doc_type,
                    last_number=0,
                )
        except IntegrityError:
            pass


@transaction.atomic
def next_document_number(*, doc_type, prefix, issued_at=None):
    issued_at = issued_at or timezone.now()
    fy = current_financial_year(issued_at)
    for attempt in range(4):
        try:
            _ensure_sequence_row(fy, doc_type)
            seq = InvoiceSequence.objects.select_for_update().get(
                financial_year=fy,
                doc_type=doc_type,
            )
            seq.last_number += 1
            seq.save(update_fields=["last_number", "updated_at"])
            clean_prefix = (prefix or "INV").strip().upper()
            doc_number = f"{clean_prefix}/{fy}/{seq.last_number:05d}"
            return doc_number, fy, seq.last_number, issued_at
        except OperationalError:
            if attempt == 3:
                raise


def _format_buyer_address(order):
    parts = [
        order.shipping_address_line_1,
        order.shipping_address_line_2,
        order.shipping_landmark,
        ", ".join(filter(None, [order.shipping_city, order.shipping_district, order.shipping_state, order.shipping_postal_code])),
        order.shipping_country,
    ]
    return ", ".join(p for p in parts if p)


@transaction.atomic
def issue_tax_invoice_for_order(order):
    locked_order = Order.objects.select_for_update().prefetch_related("items").get(pk=order.pk)
    if not locked_order.tax_enabled or not locked_order.seller_gstin or not locked_order.seller_legal_name:
        return None
    existing = OrderInvoice.objects.filter(order=locked_order).first()
    if existing is not None:
        return existing

    biz = get_business_settings()
    number, fy, seq_num, issued_at = next_document_number(
        doc_type=InvoiceSequence.DOC_TAX_INVOICE,
        prefix=biz.invoice_prefix or "INV",
    )

    line_items = []
    for item in locked_order.items.all():
        line_items.append(
            {
                "product_name": item.product_name,
                "product_sku": item.product_sku,
                "variant_sku": item.variant_sku,
                "color": item.color,
                "size": item.size,
                "material": item.material,
                "hsn_code": item.hsn_code,
                "quantity": item.quantity,
                "original_unit_price": str(item.original_unit_price),
                "unit_price": str(item.unit_price),
                "line_total": str(item.line_total),
                "gst_rate": str(item.gst_rate) if item.gst_rate is not None else "0.00",
                "taxable_value": str(item.taxable_value),
                "cgst_amount": str(item.cgst_amount),
                "sgst_amount": str(item.sgst_amount),
                "igst_amount": str(item.igst_amount),
                "tax_amount": str(item.tax_amount),
            }
        )

    return OrderInvoice.objects.create(
        order=locked_order,
        invoice_number=number,
        financial_year=fy,
        sequence_number=seq_num,
        issued_at=issued_at,
        seller_legal_name=locked_order.seller_legal_name,
        seller_gstin=locked_order.seller_gstin,
        seller_address=biz.formatted_address,
        seller_state=locked_order.seller_state,
        buyer_name=locked_order.shipping_full_name,
        buyer_address=_format_buyer_address(locked_order),
        buyer_state=locked_order.shipping_state,
        place_of_supply=locked_order.place_of_supply or locked_order.shipping_state,
        currency=locked_order.currency,
        tax_pricing_mode=locked_order.tax_pricing_mode or "exclusive",
        subtotal=locked_order.subtotal,
        product_discount=locked_order.product_discount,
        coupon_code=locked_order.coupon_code,
        coupon_discount=locked_order.coupon_discount,
        merchandise_total=locked_order.merchandise_total,
        shipping_charge=locked_order.shipping_charge,
        payment_fee=locked_order.payment_fee,
        taxable_value=locked_order.taxable_value,
        cgst_amount=locked_order.cgst_amount,
        sgst_amount=locked_order.sgst_amount,
        igst_amount=locked_order.igst_amount,
        tax_amount=locked_order.tax_amount,
        total=locked_order.total,
        line_items=line_items,
    )


@transaction.atomic
def issue_credit_note_for_order(order, *, reason="Full refund after cancellation"):
    locked_order = Order.objects.select_for_update().get(pk=order.pk)
    existing = CreditNote.objects.filter(order=locked_order).first()
    if existing is not None:
        return existing
    if not locked_order.tax_enabled or locked_order.payment_status != "refunded":
        return None
    biz = get_business_settings()
    if not biz.credit_note_enabled or not biz.tax_rules_confirmed:
        return None
    invoice = OrderInvoice.objects.filter(order=locked_order).first()
    if invoice is None:
        return None

    number, fy, seq_num, issued_at = next_document_number(
        doc_type=InvoiceSequence.DOC_CREDIT_NOTE,
        prefix=biz.credit_note_prefix or "CN",
    )
    return CreditNote.objects.create(
        order=locked_order,
        invoice=invoice,
        credit_note_number=number,
        financial_year=fy,
        sequence_number=seq_num,
        issued_at=issued_at,
        reason=(reason or "")[:255],
        taxable_value=invoice.taxable_value,
        cgst_amount=invoice.cgst_amount,
        sgst_amount=invoice.sgst_amount,
        igst_amount=invoice.igst_amount,
        tax_amount=invoice.tax_amount,
        total=invoice.total,
        snapshot={
            "invoice_number": invoice.invoice_number,
            "order_number": locked_order.order_number,
            "seller_legal_name": invoice.seller_legal_name,
            "seller_gstin": invoice.seller_gstin,
            "buyer_name": invoice.buyer_name,
            "place_of_supply": invoice.place_of_supply,
        },
    )
