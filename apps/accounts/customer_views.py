from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    login as auth_login,
    logout as auth_logout,
)
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
    require_safe,
)

from .customer_decorators import customer_required

from .customer_forms import (
    CustomerRegistrationForm,
    CustomerLoginForm,
    CustomerProfileForm,
)

from .customer_services import (
    register_customer,
    update_customer_profile,
)

from apps.cart.services import merge_guest_cart

from apps.cart.session import (
    get_guest_token,
    clear_guest_token,
)


def get_safe_next_url(request):

    next_url = (
        request.POST.get("next")
        or request.GET.get("next")
        or ""
    )

    if (
        next_url.startswith("/")
        and not next_url.startswith("//")
        and url_has_allowed_host_and_scheme(
            url=next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
    ):

        return next_url

    return reverse("customer:dashboard")


def is_customer(user):

    return (
        user.is_authenticated
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and user.role == "customer"
    )


def add_validation_errors(form, error):

    if hasattr(error, "error_dict"):

        for field, errors in error.error_dict.items():

            target = field if field in form.fields else None

            for item in errors:

                form.add_error(target, item)

    else:

        form.add_error(None, error)


@require_http_methods(["GET", "POST"])
def register_view(request):

    if request.user.is_authenticated:

        if is_customer(request.user):

            return redirect("customer:dashboard")

        return redirect("storefront:home")

    form = CustomerRegistrationForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():

        try:

            register_customer(form)

        except ValidationError as error:

            add_validation_errors(form, error)

        except IntegrityError:

            form.add_error(
                None,
                "Unable to create account. "
                "Please check your email and try again.",
            )

        else:

            messages.success(
                request,
                "Your account has been created. "
                "Please sign in.",
            )

            return redirect("customer:login")

    return render(
        request,
        "storefront/accounts/register.html",
        {
            "form": form,
        },
    )


@require_http_methods(["GET", "POST"])
def login_view(request):

    if request.user.is_authenticated:

        if is_customer(request.user):

            return redirect("customer:dashboard")

        return redirect("storefront:home")

    form = CustomerLoginForm(
        request.POST if request.method == "POST" else None
    )

    next_url = get_safe_next_url(request)

    if request.method == "POST" and form.is_valid():

        user = authenticate(
            request,
            email=form.cleaned_data["email"],
            password=form.cleaned_data["password"],
        )
        

        if user is not None and is_customer(user):

            guest_token = get_guest_token(request)

            merge_result = merge_guest_cart(
                user=user,
                guest_token=guest_token,
            )

            auth_login(request, user)

            clear_guest_token(request)

            messages.success(
                request,
                f"Welcome back, {user.first_name}!",
            )

            if merge_result.merged_quantity:
                messages.success(
                    request,
                    f"{merge_result.merged_quantity} "
                    f"item(s) added to your account cart.",
                )

                if merge_result.skipped_quantity:

                    messages.warning(
                        request,
                        f"{merge_result.skipped_quantity} "
                        f"item(s) could not be transferred "
                        f"due to stock or availability limits.",
        )

            return redirect(next_url)

        form.add_error(
            None,
            "Invalid email or password.",
        )

    return render(
        request,
        "storefront/accounts/login.html",
        {
            "form": form,
            "next": next_url,
        },
    )


@customer_required
@require_POST
def logout_view(request):

    auth_logout(request)

    messages.success(
        request,
        "You have been signed out.",
    )

    return redirect("storefront:home")


@customer_required
@require_safe
def dashboard_view(request):

    return render(
        request,
        "storefront/accounts/dashboard.html",
    )


@customer_required
@require_http_methods(["GET", "POST"])
def profile_view(request):

    form = CustomerProfileForm(
        request.POST if request.method == "POST" else None,
        instance=request.user,
    )

    if request.method == "POST" and form.is_valid():

        try:

            update_customer_profile(form)

        except ValidationError as error:

            add_validation_errors(form, error)

        except IntegrityError:

            form.add_error(
                None,
                "Unable to update your profile.",
            )

        else:

            messages.success(
                request,
                "Your profile has been updated.",
            )

            return redirect("customer:profile")

    return render(
        request,
        "storefront/accounts/profile.html",
        {
            "form": form,
        },
    )