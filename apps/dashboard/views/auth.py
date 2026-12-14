from django.contrib.auth import authenticate, login, logout
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods, require_POST

from ..decorators import studio_required


@require_http_methods(["GET", "POST"])
def login_view(request):

    if (
        request.user.is_authenticated
        and request.user.is_active
        and request.user.is_staff
    ):
        return redirect("dashboard:overview")

    error = None

    if request.method == "POST":

        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")

        user = authenticate(
            request,
            email=email,
            password=password,
        )

        if user and user.is_active and user.is_staff:

            login(request, user)

            return redirect("dashboard:overview")

        error = "Invalid email or password."

    return render(
        request,
        "dashboard/login.html",
        {"error": error},
    )


@require_POST
@studio_required
def logout_view(request):

    logout(request)

    return redirect("dashboard:login")