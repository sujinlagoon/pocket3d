from django.urls import path

from . import views, cashfree_views
from apps.payments.cashfree_lifecycle import webhook


app_name = "checkout"


from apps.payments.refund_webhook import webhook as refund_webhook
from apps.payments.razorpay_lifecycle import webhook as razorpay_webhook

urlpatterns = [
    path("webhooks/razorpay/", razorpay_webhook, name="razorpay_webhook"),
    path("webhooks/cashfree/refunds/", refund_webhook, name="cashfree_refund_webhook"),
    path("webhooks/cashfree/", webhook, name="cashfree_webhook"),
    path("cashfree/start/", cashfree_views.start, name="cashfree_start"),
    path("cashfree/<str:number>/", cashfree_views.session, name="cashfree_session"),
    path("cashfree/<str:number>/connect/", cashfree_views.connect, name="cashfree_connect"),
    path("cod/", views.place_cod, name="place_cod"),
    path("coupon/apply/", views.checkout_apply_coupon, name="apply_coupon"),
    path("coupon/remove/", views.checkout_remove_coupon, name="remove_coupon"),
    path("success/<str:number>/", views.order_success, name="success"),

    path(
        "",
        views.checkout_detail,
        name="detail",
    ),

]
