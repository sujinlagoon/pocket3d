from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4


def make_pdf(order, packing=False):
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    def p(value):
        return Paragraph(escape(str(value)), styles['BodyText'])
    title = 'Packing slip' if packing else 'Order statement - not a tax invoice'
    story = [Paragraph('Pocket3D', styles['Title']), Paragraph(title, styles['Heading2']), p(order.order_number), p(order.created_at.strftime('%d %b %Y')), Spacer(1,12)]
    for value in (order.shipping_full_name, order.shipping_address_line_1, order.shipping_address_line_2, order.shipping_landmark, order.shipping_city, order.shipping_district, order.shipping_state, order.shipping_postal_code, order.shipping_country, order.shipping_phone_number):
        if value: story.append(p(value))
    story.append(Spacer(1,12))
    rows = [[p('Product / SKU / variant'), p('Qty'), p('Fulfilment' if packing else 'Amount (INR)')]]
    for item in order.items.all():
        rows.append([p(' / '.join(filter(None,[item.product_name,item.product_sku,item.variant_sku,item.color,item.size,item.material]))),p(item.quantity),p(item.get_fulfillment_type_display() if packing else item.line_total)])
    table = Table(rows,colWidths=[315,45,130],repeatRows=1)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eeeeee')),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,-1),0.4,colors.lightgrey)]))
    story.append(table)
    if not packing:
        for label,value in [('Subtotal',order.subtotal),('Discount',order.discount),('Shipping',order.shipping_charge),('Payment fee',order.payment_fee),('Total',order.total)]: story.append(p(f'{label}: INR {value:.2f}'))
        story.append(p(f'Payment: {order.payment_method.upper()} / {order.get_payment_status_display()}'))
        story.append(p('Development / sandbox record. Not proof of real payment or a GST tax invoice.'))
    else: story.append(p('Check quantities, variants and packaging before dispatch.'))
    SimpleDocTemplate(buffer,pagesize=A4,rightMargin=48,leftMargin=48).build(story)
    return buffer.getvalue()
