from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.urls import reverse


def customer_required(view_function):

    @wraps(view_function)
    def wrapper(request, *args, **kwargs):

        user = request.user

        if not user.is_authenticated:

            return redirect_to_login(
                request.get_full_path(),
                login_url=reverse("customer:login"),
            )

        if (
            not user.is_active
            or user.is_staff
            or user.is_superuser
            or user.role != "customer"
        ):

            raise PermissionDenied

        return view_function(
            request,
            *args,
            **kwargs,
        )

    return wrapper