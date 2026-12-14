from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def studio_required(view_func):

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):

        if not request.user.is_authenticated:
            return redirect("dashboard:login")

        if not request.user.is_active or not request.user.is_staff:
            raise PermissionDenied

        return view_func(request, *args, **kwargs)

    return wrapper