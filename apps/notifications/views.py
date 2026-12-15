from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.accounts.customer_decorators import customer_required

from .constants import NotificationAudience
from .models import validate_internal_path
from .selectors import get_unread_notification_count, get_user_notifications
from .services import mark_all_notifications_read, mark_notification_read


@never_cache
@customer_required
@require_safe
def notification_list(request):
    unread_only = request.GET.get("filter") == "unread"
    qs = get_user_notifications(
        request.user,
        audience=NotificationAudience.CUSTOMER,
        unread_only=unread_only,
    )
    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    for item in page_obj:
        try:
            validate_internal_path(item.action_url)
            item.safe_action_url = item.action_url
        except ValidationError:
            item.safe_action_url = ""
    return render(
        request,
        "storefront/notifications/list.html",
        {
            "page_obj": page_obj,
            "unread_only": unread_only,
            "unread_count": get_unread_notification_count(
                request.user,
                audience=NotificationAudience.CUSTOMER,
            ),
        },
    )


@never_cache
@customer_required
@require_POST
def notification_mark_read(request, pk):
    notif = mark_notification_read(
        user=request.user,
        notification_id=pk,
        audience=NotificationAudience.CUSTOMER,
    )
    if notif is None:
        raise Http404
    return redirect("notifications:list")


@never_cache
@customer_required
@require_POST
def notification_mark_all_read(request):
    mark_all_notifications_read(
        user=request.user,
        audience=NotificationAudience.CUSTOMER,
    )
    messages.success(request, "All notifications marked as read.")
    return redirect("notifications:list")
