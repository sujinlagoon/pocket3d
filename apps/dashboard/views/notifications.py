from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.notifications.constants import (
    DeliveryStatus,
    NotificationAudience,
    NotificationCategory,
)
from apps.notifications.models import EmailNotification, validate_internal_path
from apps.notifications.selectors import (
    get_email_log_statistics,
    get_email_logs,
    get_unread_notification_count,
    get_user_notifications,
)
from apps.notifications.services import (
    deliver_email_notification,
    mark_all_notifications_read,
    mark_notification_read,
)

from ..decorators import studio_required


@never_cache
@studio_required
@require_safe
def staff_notifications(request):
    unread_only = request.GET.get("filter") == "unread"
    qs = get_user_notifications(
        request.user,
        audience=NotificationAudience.STAFF,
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
        "dashboard/notifications/alerts.html",
        {
            "page_title": "Operational Alerts",
            "page_obj": page_obj,
            "unread_only": unread_only,
            "unread_count": get_unread_notification_count(
                request.user,
                audience=NotificationAudience.STAFF,
            ),
        },
    )


@never_cache
@studio_required
@require_POST
def staff_notification_read(request, pk):
    notif = mark_notification_read(
        user=request.user,
        notification_id=pk,
        audience=NotificationAudience.STAFF,
    )
    if notif is None:
        raise Http404
    return redirect("dashboard:staff_notifications")


@never_cache
@studio_required
@require_POST
def staff_notification_read_all(request):
    mark_all_notifications_read(
        user=request.user,
        audience=NotificationAudience.STAFF,
    )
    messages.success(request, "All operational alerts marked as read.")
    return redirect("dashboard:staff_notifications")


@never_cache
@studio_required
@permission_required("notifications.view_emailnotification", raise_exception=True)
@require_safe
def email_log_list(request):
    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    category = request.GET.get("category", "")
    logs = get_email_logs(search=search, status=status, category=category)
    page_obj = Paginator(logs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/notifications/email_list.html",
        {
            "page_title": "Email Delivery Logs",
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "category": category,
            "statuses": DeliveryStatus.choices,
            "categories": NotificationCategory.choices,
            "stats": get_email_log_statistics(),
        },
    )


@never_cache
@studio_required
@permission_required("notifications.view_emailnotification", raise_exception=True)
@require_safe
def email_log_detail(request, pk):
    log = get_object_or_404(EmailNotification.objects.select_related("user"), pk=pk)
    can_retry = (
        request.user.has_perm("notifications.change_emailnotification")
        and log.is_retryable
        and log.status in (DeliveryStatus.FAILED, DeliveryStatus.RETRYING, DeliveryStatus.PENDING)
    )
    show_context = log.category != NotificationCategory.SECURITY and log.is_retryable
    return render(
        request,
        "dashboard/notifications/email_detail.html",
        {
            "page_title": f"Email Log #{log.pk}",
            "log": log,
            "can_retry": can_retry,
            "show_context": show_context,
        },
    )


@never_cache
@studio_required
@permission_required("notifications.change_emailnotification", raise_exception=True)
@require_POST
def email_log_retry(request, pk):
    log = get_object_or_404(EmailNotification, pk=pk)
    if not log.is_retryable or log.category == NotificationCategory.SECURITY:
        messages.error(request, "Security token emails cannot be manually retried from logs.")
        return redirect("dashboard:email_log_detail", pk=log.pk)
    if log.status == DeliveryStatus.SENT:
        messages.info(request, "This email was already delivered.")
        return redirect("dashboard:email_log_detail", pk=log.pk)

    updated = deliver_email_notification(log.pk, force_retry=True)
    if updated and updated.status == DeliveryStatus.SENT:
        messages.success(request, "Email delivered successfully on retry.")
    else:
        messages.error(request, "Retry attempt did not succeed; check error details.")
    return redirect("dashboard:email_log_detail", pk=log.pk)
