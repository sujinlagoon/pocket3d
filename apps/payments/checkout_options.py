from .services import available_methods

def checkout_options(summary, address):
    if address is None or summary is None or summary.total <= 0:
        return []
    options = []
    for method in available_methods():
        # Online checkout remains locked until verified payment handling exists.
        if method.code != "cod":
            continue
        fee = method.cod_fee if method.code == 'cod' else 0
        if method.code == 'cod':
            pins = {p.strip() for p in method.cod_pincodes.split(',') if p.strip()}
            if pins and address.postal_code not in pins:
                continue
            if not method.cod_min <= summary.total <= method.cod_max:
                continue
            if not method.cod_made_to_order and any(line.item.product.fulfillment_type == 'made_to_order' for line in summary.cart_summary.lines):
                continue
        options.append({'code': method.code, 'name': method.get_code_display(), 'fee': fee, 'total': summary.total + fee, 'default': method.is_default})
    if options and not any(option['default'] for option in options):
        options[0]['default'] = True
    return options
