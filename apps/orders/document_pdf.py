from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def make_pdf(order, packing=False, invoice=None, credit_note=None):
    buffer = BytesIO()
    styles = getSampleStyleSheet()

    def p(value):
        return Paragraph(escape(str(value)), styles["BodyText"])

    if packing:
        title = "Packing slip"
    elif credit_note is not None:
        title = f"GST Credit Note — {credit_note.credit_note_number}"
    elif invoice is not None:
        title = f"Tax Invoice — {invoice.invoice_number}"
    else:
        title = "Order statement - not a tax invoice"

    brand_name = invoice.seller_legal_name if invoice is not None and not packing else "Pocket3D"
    story = [
        Paragraph(escape(str(brand_name)), styles["Title"]),
        Paragraph(escape(title), styles["Heading2"]),
        p(f"Order: {order.order_number}"),
        p(
            f"Issued: {credit_note.issued_at.strftime('%d %b %Y')}"
            if credit_note is not None
            else f"Invoice date: {invoice.issued_at.strftime('%d %b %Y')}"
            if invoice is not None and not packing
            else order.created_at.strftime("%d %b %Y")
        ),
        Spacer(1, 10),
    ]

    if invoice is not None and not packing:
        story.append(p(f"Seller GSTIN: {invoice.seller_gstin} | State: {invoice.seller_state}"))
        if invoice.seller_address:
            story.append(p(f"Registered address: {invoice.seller_address}"))
        story.append(p(f"Place of supply: {invoice.place_of_supply} (FY {invoice.financial_year})"))
        story.append(Spacer(1, 8))

    for value in (
        order.shipping_full_name,
        order.shipping_address_line_1,
        order.shipping_address_line_2,
        order.shipping_landmark,
        order.shipping_city,
        order.shipping_district,
        order.shipping_state,
        order.shipping_postal_code,
        order.shipping_country,
        order.shipping_phone_number,
    ):
        if value:
            story.append(p(value))
    story.append(Spacer(1, 12))

    if packing:
        rows = [[p("Product / SKU / variant"), p("Qty"), p("Fulfilment")]]
        for item in order.items.all():
            rows.append([
                p(" / ".join(filter(None, [item.product_name, item.product_sku, item.variant_sku, item.color, item.size, item.material]))),
                p(item.quantity),
                p(item.get_fulfillment_type_display()),
            ])
        table = Table(rows, colWidths=[315, 45, 130], repeatRows=1)
    elif invoice is not None:
        rows = [[p("Item / HSN"), p("Qty"), p("Taxable (INR)"), p("Tax (INR)"), p("Total (INR)")]]
        for item in invoice.line_items:
            desc = " / ".join(filter(None, [item.get("product_name"), item.get("product_sku"), item.get("variant_sku")]))
            hsn = item.get("hsn_code") or "-"
            rate = item.get("gst_rate", "0.00")
            rows.append([
                p(f"{desc} (HSN: {hsn}, GST {rate}%)"),
                p(item.get("quantity", "")),
                p(item.get("taxable_value", "0.00")),
                p(item.get("tax_amount", "0.00")),
                p(item.get("line_total", "0.00")),
            ])
        table = Table(rows, colWidths=[230, 35, 80, 70, 75], repeatRows=1)
    else:
        rows = [[p("Product / SKU / variant"), p("Qty"), p("Amount (INR)")]]
        for item in order.items.all():
            rows.append([
                p(" / ".join(filter(None, [item.product_name, item.product_sku, item.variant_sku, item.color, item.size, item.material]))),
                p(item.quantity),
                p(item.line_total),
            ])
        table = Table(rows, colWidths=[315, 45, 130], repeatRows=1)

    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 10))

    if packing:
        story.append(p("Check quantities, variants and packaging before dispatch."))
    elif credit_note is not None:
        story.append(p(f"Against Tax Invoice: {invoice.invoice_number}"))
        if credit_note.reason:
            story.append(p(f"Reason: {credit_note.reason}"))
        for label, value in (
            ("Credited taxable value", credit_note.taxable_value),
            ("CGST", credit_note.cgst_amount),
            ("SGST", credit_note.sgst_amount),
            ("IGST", credit_note.igst_amount),
            ("Total credit", credit_note.total),
        ):
            story.append(p(f"{label}: INR {value:.2f}"))
    elif invoice is not None:
        summary_rows = [
            ("Subtotal", invoice.subtotal),
            ("Product discount", invoice.product_discount),
        ]
        if invoice.coupon_code or invoice.coupon_discount:
            summary_rows.append(
                (f"Coupon ({invoice.coupon_code})" if invoice.coupon_code else "Coupon discount", invoice.coupon_discount)
            )
        summary_rows.extend([
            ("Taxable value", invoice.taxable_value),
            ("CGST", invoice.cgst_amount),
            ("SGST", invoice.sgst_amount),
            ("IGST", invoice.igst_amount),
            ("Shipping", invoice.shipping_charge),
            ("Payment fee", invoice.payment_fee),
            ("Invoice Total", invoice.total),
        ])
        for label, value in summary_rows:
            story.append(p(f"{label}: INR {value:.2f}"))
        story.append(p(f"Tax pricing mode: {invoice.tax_pricing_mode}"))
        story.append(p(f"Payment: {order.payment_method.upper()} / {order.get_payment_status_display()}"))
    else:
        summary_rows = [("Subtotal", order.subtotal), ("Product discount", order.product_discount)]
        if order.coupon_code or order.coupon_discount:
            summary_rows.append(
                (f"Coupon ({order.coupon_code})" if order.coupon_code else "Coupon discount", order.coupon_discount)
            )
        summary_rows.extend([("Shipping", order.shipping_charge), ("Payment fee", order.payment_fee), ("Total", order.total)])
        for label, value in summary_rows:
            story.append(p(f"{label}: INR {value:.2f}"))
        story.append(p(f"Payment: {order.payment_method.upper()} / {order.get_payment_status_display()}"))
        story.append(p("Development / sandbox record. Not proof of real payment or a GST tax invoice."))

    SimpleDocTemplate(buffer, pagesize=A4, rightMargin=48, leftMargin=48).build(story)
    return buffer.getvalue()
