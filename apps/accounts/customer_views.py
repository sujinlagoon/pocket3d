from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login as auth_login,
    logout as auth_logout,
    update_session_auth_hash,
)
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
    require_safe,
)

from .rate_limit import (
    clear_login_failures,
    is_login_rate_limited,
    record_login_failure,
)
from .customer_decorators import customer_required

from .customer_forms import (
    CustomerRegistrationForm,
    CustomerLoginForm,
    CustomerProfileForm,
    CustomerPasswordResetRequestForm,
    ResendVerificationForm,
)

from .customer_services import (
    register_customer,
    update_customer_profile,
    send_customer_verification_email,
    verify_customer_email_token,
    send_customer_password_reset_email,
    resolve_password_reset_user,
    send_password_changed_email,
)

from apps.notifications.exceptions import RateLimitExceededError

from apps.cart.services import merge_guest_cart

from apps.cart.session import (
    get_guest_token,
    clear_guest_token,
)
from apps.cms.selectors import get_required_registration_legal_pages
from apps.cms.services import get_business_settings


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

    legal_pages = get_required_registration_legal_pages()
    biz = get_business_settings()
    require_policies = bool(biz.require_legal_consent and legal_pages)

    form = CustomerRegistrationForm(
        request.POST if request.method == "POST" else None,
        require_policies=require_policies,
    )

    if request.method == "POST" and form.is_valid():

        try:

            user = register_customer(form, accepted_legal_pages=legal_pages)

        except ValidationError as error:

            add_validation_errors(form, error)

        except IntegrityError:

            form.add_error(
                None,
                "Unable to create account. "
                "Please check your email and try again.",
            )

        else:

            send_customer_verification_email(
                user,
                request=request,
                enforce_rate_limit=False,
            )

            messages.success(
                request,
                "Your account has been created. "
                "Please check your email to verify your address and sign in.",
            )

            return redirect("customer:login")

    return render(
        request,
        "storefront/accounts/register.html",
        {
            "form": form,
            "legal_pages": legal_pages,
            "require_policies": require_policies,
        },
    )


@never_cache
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
        email = form.cleaned_data["email"]
        if is_login_rate_limited(request, "customer", email):
            form.add_error(
                None,
                "Too many failed sign-in attempts. Please wait a few minutes and try again.",
            )
            return render(
                request,
                "storefront/accounts/login.html",
                {"form": form, "next": next_url},
                status=429,
            )

        user = authenticate(
            request,
            email=email,
            password=form.cleaned_data["password"],
        )

        if user is not None and is_customer(user):
            clear_login_failures(request, "customer", email)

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

            if getattr(merge_result, "coupon_notice", ""):
                messages.warning(
                    request,
                    merge_result.coupon_notice,
                )

            return redirect(next_url)

        record_login_failure(request, "customer", email)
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


@never_cache
@require_safe
def verify_email_view(request, token):
    user, outcome = verify_customer_email_token(token)
    if outcome == "verified":
        messages.success(request, "Your email address has been verified.")
    elif outcome == "already_verified":
        messages.info(request, "Your email address is already verified.")
    else:
        messages.error(request, "This verification link is invalid or has expired.")
    return render(
        request,
        "storefront/accounts/verify_email_status.html",
        {"outcome": outcome, "verified_user": user},
    )


@never_cache
@require_POST
def resend_verification_view(request):
    if request.user.is_authenticated:
        if not is_customer(request.user):
            return redirect("storefront:home")
        if request.user.is_email_verified:
            messages.info(request, "Your email address is already verified.")
            return redirect("customer:profile")
        try:
            send_customer_verification_email(request.user, request=request, enforce_rate_limit=True)
        except RateLimitExceededError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Verification email sent. Please check your inbox.")
        return redirect(request.POST.get("next") if request.POST.get("next") in ("/account/", "/account/profile/") else "customer:profile")

    form = ResendVerificationForm(request.POST)
    if form.is_valid():
        email = form.cleaned_data.get("email")
        if email:
            UserModel = get_user_model()
            target = UserModel.objects.filter(
                email__iexact=email,
                role="customer",
                is_active=True,
                is_staff=False,
                is_superuser=False,
                is_email_verified=False,
            ).first()
            if target is not None:
                try:
                    send_customer_verification_email(target, request=request, enforce_rate_limit=True)
                except RateLimitExceededError:
                    pass
    messages.success(
        request,
        "If an eligible unverified account exists for that email, a verification link has been sent.",
    )
    return redirect("customer:login")


@never_cache
@require_http_methods(["GET", "POST"])
def password_reset_request_view(request):
    form = CustomerPasswordResetRequestForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        send_customer_password_reset_email(
            form.cleaned_data["email"],
            request=request,
        )
        return redirect("customer:password_reset_done")
    return render(
        request,
        "storefront/accounts/password_reset.html",
        {"form": form},
    )


@never_cache
@require_safe
def password_reset_done_view(request):
    return render(request, "storefront/accounts/password_reset_done.html")


@never_cache
@require_http_methods(["GET", "POST"])
def password_reset_confirm_view(request, uidb64, token):
    user = resolve_password_reset_user(uidb64, token)
    if user is None:
        return render(
            request,
            "storefront/accounts/password_reset_confirm.html",
            {"validlink": False, "form": None},
            status=200,
        )
    form = SetPasswordForm(user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        send_password_changed_email(user)
        return redirect("customer:password_reset_complete")
    return render(
        request,
        "storefront/accounts/password_reset_confirm.html",
        {"validlink": True, "form": form},
    )


@never_cache
@require_safe
def password_reset_complete_view(request):
    return render(request, "storefront/accounts/password_reset_complete.html")


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def password_change_view(request):
    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        send_password_changed_email(user)
        messages.success(request, "Your password has been updated.")
        return redirect("customer:profile")
    return render(
        request,
        "storefront/accounts/password_change.html",
        {"form": form},
    )