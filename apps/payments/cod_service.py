from decimal import Decimal
from django.core import signing
from uuid import uuid4

def money(value):
    return str(Decimal(value).quantize(Decimal('0.01')))

def order_quote(address_id, rows, total, coupon_code='', tax_mode='', tax_amount=Decimal('0.00')):
    quote = [address_id, sorted([[r.product_id, r.variant_id or 0, r.quantity, money(r.unit_price)] for r in rows]), money(total)]
    if coupon_code:
        quote.append(coupon_code)
    if tax_mode:
        quote.append(['tax', tax_mode, money(tax_amount)])
    return quote

def make_cod_token(user, address, summary, options):
    option = next((o for o in options if o['code'] == 'cod'), None)
    if not address or not option or summary.total <= 0:
        return ''
    rows = sorted([[l.item.product_id, l.item.variant_id or 0, l.item.quantity, money(l.unit_price)] for l in summary.cart_summary.lines])
    quote = [address.pk, rows, money(option['total'])]
    if getattr(summary, 'coupon_code', ''):
        quote.append(summary.coupon_code)
    if getattr(summary, 'tax_enabled', False):
        quote.append(['tax', summary.tax_pricing_mode, money(summary.tax_amount)])
    return signing.dumps({'user': user.pk, 'key': str(uuid4()), 'quote': quote}, salt='pocket3d.cod')
