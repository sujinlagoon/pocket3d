from decimal import Decimal
from django.core import signing
from uuid import uuid4

def money(value):
    return str(Decimal(value).quantize(Decimal('0.01')))

def order_quote(address_id, rows, total):
    return [address_id, sorted([[r.product_id, r.variant_id or 0, r.quantity, money(r.unit_price)] for r in rows]), money(total)]

def make_cod_token(user, address, summary, options):
    option = next((o for o in options if o['code'] == 'cod'), None)
    if not address or not option:
        return ''
    rows = sorted([[l.item.product_id, l.item.variant_id or 0, l.item.quantity, money(l.unit_price)] for l in summary.cart_summary.lines])
    return signing.dumps({'user': user.pk, 'key': str(uuid4()), 'quote': [address.pk, rows, money(option['total'])]}, salt='pocket3d.cod')
