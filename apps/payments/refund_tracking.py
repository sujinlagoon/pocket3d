from apps.payments.refunds import identity, GatewayError

def tracking(order):
    if order.payment_method != 'cashfree':
        return None
    from .models import RefundLedger
    ledger = RefundLedger.objects.filter(order=order).first()
    if ledger:
        return {'state':ledger.state,'reference':ledger.reference,'amount':ledger.amount}
    events = order.studio_activity.filter(action__in=['refund_start','refund_status']).order_by('created_at','pk')
    if not events.exists():
        return None
    state = 'INITIATED'
    for event in events:
        if event.action == 'refund_status':
            state = event.after
    if order.payment_status == 'refunded':
        state = 'SUCCESS'
    try:
        _, reference, _ = identity(order)
    except GatewayError:
        reference = ''
    return {'state':state,'reference':reference,'amount':order.total}
