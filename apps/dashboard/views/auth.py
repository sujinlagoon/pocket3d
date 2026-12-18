from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.rate_limit import (
    clear_login_failures,
    reserve_login_attempt,
)

from ..decorators import studio_required


@never_cache
@require_http_methods(["GET", "POST"])
def login_view(request):
    if (
        request.user.is_authenticated
        and request.user.is_active
        and request.user.is_staff
    ):
        return redirect("dashboard:overview")

    error = None
    status_code = 200

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")

        reservation = reserve_login_attempt(request, "studio", email)
        if reservation is None:
            error = "Too many failed sign-in attempts. Please wait a few minutes and try again."
            status_code = 429
        else:
            user = authenticate(
                request,
                email=email,
                password=password,
            )

            if user and user.is_active and user.is_staff:
                clear_login_failures(reservation)
                login(request, user)
                return redirect("dashboard:overview")

            error = "Invalid email or password."

    return render(
        request,
        "dashboard/login.html",
        {"error": error},
        status=status_code,
    )


@never_cache
@require_POST
@studio_required
def logout_view(request):
    logout(request)
    return redirect("dashboard:login")
