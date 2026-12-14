from apps.payments.views import settings_page as payment_settings_page
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):

    return JsonResponse(
        {
            "status": "ok",
            "application": "Pocket3D",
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

]


if settings.DEBUG:

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )