from django.urls import path

from . import customer_views


app_name = "customer"


urlpatterns = [

    path(
        "",
        customer_views.dashboard_view,
        name="dashboard",
    ),

    path(
        "register/",
        customer_views.register_view,
        name="register",
    ),

    path(
        "login/",
        customer_views.login_view,
        name="login",
    ),

    path(
        "logout/",
        customer_views.logout_view,
        name="logout",
    ),

    path(
        "profile/",
        customer_views.profile_view,
        name="profile",
    ),

    path(
        "verify-email/resend/",
        customer_views.resend_verification_view,
        name="resend_verification",
    ),

    path(
        "verify-email/<str:token>/",
        customer_views.verify_email_view,
        name="verify_email",
    ),

    path(
        "password-change/",
        customer_views.password_change_view,
        name="password_change",
    ),

    path(
        "password-reset/",
        customer_views.password_reset_request_view,
        name="password_reset",
    ),

    path(
        "password-reset/done/",
        customer_views.password_reset_done_view,
        name="password_reset_done",
    ),

    path(
        "password-reset/confirm/<uidb64>/<token>/",
        customer_views.password_reset_confirm_view,
        name="password_reset_confirm",
    ),

    path(
        "password-reset/complete/",
        customer_views.password_reset_complete_view,
        name="password_reset_complete",
    ),

]