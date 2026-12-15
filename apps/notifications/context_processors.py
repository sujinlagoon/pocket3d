from apps.cart.session import is_customer_user

from .constants import NotificationAudience
from .selectors import get_unread_notification_count


def notifications_context(request):
    match = request.resolver_match
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or not user.is_active:
        return {
            "unread_notification_count": 0,
            "staff_unread_notification_count": 0,
        }

    if match and match.namespace in ("dashboard", "studio_orders"):
        if user.is_staff:
            return {
                "unread_notification_count": 0,
                "staff_unread_notification_count": get_unread_notification_count(
                    user,
                    NotificationAudience.STAFF,
                ),
            }
        return {
            "unread_notification_count": 0,
            "staff_unread_notification_count": 0,
        }

    if is_customer_user(user):
        return {
            "unread_notification_count": get_unread_notification_count(
                user,
                NotificationAudience.CUSTOMER,
            ),
            "staff_unread_notification_count": 0,
        }

    if user.is_staff:
        return {
            "unread_notification_count": 0,
            "staff_unread_notification_count": get_unread_notification_count(
                user,
                NotificationAudience.STAFF,
            ),
        }

    return {
        "unread_notification_count": 0,
        "staff_unread_notification_count": 0,
    }
