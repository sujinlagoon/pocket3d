import json
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.core.exceptions import ValidationError
from decouple import config
from .cashfree_lifecycle import signature_valid
from .models import RefundLedger
from .refunds import execute, GatewayError

@csrf_exempt
@require_POST
def webhook(request):
    if not settings.DEBUG:
        return HttpResponse(status=404)
    raw=request.body
    if len(raw)>262144:
        return HttpResponse(status=413)
    if not signature_valid(raw,request.headers.get('x-webhook-timestamp',''),request.headers.get('x-webhook-signature',''),config('CASHFREE_TEST_SECRET_KEY',default='')):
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
