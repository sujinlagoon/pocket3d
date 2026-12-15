import json
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.core.exceptions import ValidationError
from decouple import config
from .cashfree_lifecycle import signature_valid
from .gateways.config import active_gateway_mode, gateway_runtime_allowed
from .models import RefundLedger
from .refunds import execute, GatewayError

@csrf_exempt
@require_POST
def webhook(request):
    allow_live = config('PAYMENTS_ALLOW_LIVE', default=False, cast=bool)
    allow_sandbox = settings.DEBUG or config('PAYMENTS_ALLOW_SANDBOX', default=False, cast=bool)
    if not allow_live and not allow_sandbox:
        return HttpResponse(status=404)
    mode = active_gateway_mode('cashfree', default='live' if (not settings.DEBUG and allow_live) else 'test')
    if not gateway_runtime_allowed('cashfree', mode):
        return HttpResponse(status=404)
    secret_env = 'CASHFREE_LIVE_SECRET_KEY' if mode == 'live' else 'CASHFREE_TEST_SECRET_KEY'
    raw=request.body
    if len(raw)>262144:
        return HttpResponse(status=413)
    if not signature_valid(raw,request.headers.get('x-webhook-timestamp',''),request.headers.get('x-webhook-signature',''),config(secret_env,default='')):
        return HttpResponse(status=403)
    try:
        event=json.loads(raw)
        data=event['data']['refund']
        ledger=RefundLedger.objects.get(reference=data['refund_id'],provider_order_id=data['order_id'])
    except (ValueError,KeyError,TypeError,RefundLedger.DoesNotExist):
        return HttpResponse(status=400)
    if ledger.state=='SUCCESS':
        return HttpResponse(status=200)
    approval=ledger.order.studio_activity.filter(action='refund_start').select_related('actor').order_by('pk').first()
    if not approval:
        return HttpResponse(status=503)
    try:
        execute(ledger.order_id,approval.actor,start=False)
    except (GatewayError,ValidationError):
        return HttpResponse(status=503)
    return HttpResponse(status=200)
