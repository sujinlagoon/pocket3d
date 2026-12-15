from django.db.models import Count, Q

from .constants import DeliveryStatus, NotificationAudience, NotificationCategory
from .models import EmailNotification, Notification


def get_user_notifications(user, audience=NotificationAudience.CUSTOMER, unread_only=False):
    qs = Notification.objects.filter(user=user, audience=audience)
    if unread_only:
        qs = qs.filter(is_read=False)
    return qs.order_by("-created_at", "-pk")


def get_unread_notification_count(user, audience=NotificationAudience.CUSTOMER):
    if not user or not user.is_authenticated:
        return 0
    return Notification.objects.filter(
        user=user,
        audience=audience,
        is_read=False,
    ).count()


def get_email_logs(search="", status="", category=""):
    qs = EmailNotification.objects.select_related("user")
    if search:
        qs = qs.filter(
            Q(recipient_email__icontains=search)
            | Q(event_type__icontains=search)
            | Q(subject__icontains=search)
        )
    if status in DeliveryStatus.values:
        qs = qs.filter(status=status)
    if category in NotificationCategory.values:
        qs = qs.filter(category=category)
    return qs.order_by("-created_at", "-pk")


def get_email_log_statistics():
    return EmailNotification.objects.aggregate(
        total=Count("pk"),
        sent=Count("pk", filter=Q(status=DeliveryStatus.SENT)),
        retrying=Count("pk", filter=Q(status__in=[DeliveryStatus.PENDING, DeliveryStatus.RETRYING])),
        failed=Count("pk", filter=Q(status=DeliveryStatus.FAILED)),
    )
