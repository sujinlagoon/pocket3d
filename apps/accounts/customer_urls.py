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

]