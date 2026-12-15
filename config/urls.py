from django.conf import settings
from django.conf.urls.static import static
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.payments.views import settings_page as payment_settings_page


@never_cache
@require_safe
def health_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse(
            {
                "status": "degraded",
                "application": "Pocket3D",
                "database": "unavailable",
            },
            status=503,
        )
    return JsonResponse(
        {
            "status": "ok",
            "application": "Pocket3D",
            "database": "ok",
        }
    )


urlpatterns = [
    path("account/orders/", include("apps.orders.customer_urls")), 
    path("studio/orders/", include("apps.orders.studio_urls")),
    path("studio/settings/payments/", payment_settings_page, name="payment_settings"),

    path(
        "health/",
        health_check,
        name="health_check",
    ),

    path(
        "studio/",
        include("apps.dashboard.urls"),
    ),

    path(
        "account/",
        include("apps.accounts.customer_urls"),
    ),

    path(
        "",
        include("apps.storefront.urls"),
    ),

    path("cart/", include("apps.cart.urls")),

    path("wishlist/", include("apps.wishlist.urls")),

    path("account/addresses/", include("apps.addresses.urls")),

    path("checkout/", include("apps.checkout.urls")),

    path("reviews/", include("apps.reviews.urls")),

    path("notifications/", include("apps.notifications.urls")),

]


if settings.DEBUG:

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )