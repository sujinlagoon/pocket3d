from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.db import transaction
from .studio_views import access
from .models import Order
from apps.payments.refunds import execute
from apps.payments.gateways.cashfree_checkout import GatewayError

@transaction.non_atomic_requests
@never_cache
@access(True)
@require_POST
def refund_action(request, pk):
    get_object_or_404(Order,pk=pk)
    action=request.POST.get('action')
    if action not in ('start','check'):
        messages.error(request,'Invalid refund action.')
    else:
        try:
            state=execute(pk,request.user,start=action=='start')
        except (GatewayError,ValidationError):
            messages.error(request,'Refund not confirmed. Check status before retrying with the same reference.')
        else:
            messages.success(request,'Gateway refund status: '+state)
    return redirect('studio_orders:detail',pk=pk)
