from django.core.exceptions import PermissionDenied
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.contrib.auth.views import redirect_to_login
from .models import PaymentMethod, SettingsAudit
from .forms import PaymentMethodForm
from .services import can_manage, update_method
from .gateways.config import credentials_ready

@never_cache
@require_http_methods(['GET','POST'])
def settings_page(request):
    if not request.user.is_authenticated: return redirect_to_login(request.get_full_path(),'/studio/login/')
    if not can_manage(request.user): raise PermissionDenied
    invalid = None
    if request.method == 'POST':
        method = get_object_or_404(PaymentMethod,code=request.POST.get('code'))
        form,ok = update_method(request.user,method.code,request.POST)
        if ok: return redirect('payment_settings')
        invalid = (method.code,form)
    rows = [(m,invalid[1] if invalid and invalid[0]==m.code else PaymentMethodForm(instance=m),credentials_ready(m.code,m.mode)) for m in PaymentMethod.objects.all()]
    return render(request,'dashboard/payments/settings.html',{'page_title':'Payment Settings','rows':rows,'audits':SettingsAudit.objects.select_related('actor','method').order_by('-pk')[:30]},status=400 if invalid else 200)
