from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect, render

from django.views.decorators.cache import never_cache

from django.views.decorators.http import (
    require_safe,
    require_POST,
    require_http_methods,
)

from apps.accounts.customer_decorators import (
    customer_required,
)

from .constants import MAX_ADDRESSES_PER_CUSTOMER

from .exceptions import (
    AddressError,
    AddressNotFoundError,
)

from .forms import CustomerAddressForm

from .selectors import (
    get_customer_addresses,
    get_customer_address,
)

from .services import (
    create_address,
    update_address,
    delete_address,
    set_default_address,
)

from apps.checkout.services import select_shipping_address


def get_address_or_404(user, address_id):

    address = get_customer_address(
        user,
        address_id,
    )

    if address is None:

        raise Http404("Address not found.")

    return address


def add_form_error(form, error):

    if isinstance(error, ValidationError):

        if hasattr(error, "error_dict"):

            for field, errors in error.error_dict.items():

                target = (
                    field
                    if field in form.fields
                    else None
                )

                for item in errors:

                    form.add_error(
                        target,
                        item,
                    )

        else:

            form.add_error(None, error)

    elif isinstance(error, IntegrityError):

        form.add_error(
            None,
            "Unable to save the address. Please try again.",
        )

    else:

        form.add_error(
            None,
            str(error),
        )


@never_cache
@customer_required
@require_safe
def address_list(request):

    addresses = list(
        get_customer_addresses(request.user)
    )

    return render(
        request,
        "storefront/addresses/list.html",
        {
            "addresses": addresses,
            "address_count": len(addresses),
            "max_addresses": MAX_ADDRESSES_PER_CUSTOMER,
            "can_add_address": (
                len(addresses)
                < MAX_ADDRESSES_PER_CUSTOMER
            ),
        },
    )


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def address_create(request):

    return_to_checkout = (
        request.POST.get("return_to") == "checkout"
        if request.method == "POST"
        else request.GET.get("return_to") == "checkout"
    )

    initial = {
        "full_name": request.user.get_full_name(),
        "phone_number": request.user.phone_number,
    }

    form = CustomerAddressForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
    )

    if request.method == "POST" and form.is_valid():

        try:

            address = create_address(
                request.user,
                form,
            )

        except (
            AddressError,
            ValidationError,
            IntegrityError,
        ) as error:

            add_form_error(form, error)

        else:

            messages.success(
                request,
                "Address added successfully.",
            )

            if return_to_checkout:

                select_shipping_address(
                    request,
                    address.pk,
                )

                return redirect("checkout:detail")

            return redirect("addresses:list")

    return render(
        request,
        "storefront/addresses/form.html",
        {
            "form": form,
            "page_title": "Add new address",
            "submit_label": "Save address",
            "is_edit": False,
            "return_to_checkout": return_to_checkout,
        },
    )


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def address_update(request, pk):

    address = get_address_or_404(
        request.user,
        pk,
    )

    form = CustomerAddressForm(
        request.POST if request.method == "POST" else None,
        instance=address,
    )

    if request.method == "POST" and form.is_valid():

        try:

            update_address(
                request.user,
                pk,
                form,
            )

        except AddressNotFoundError:

            raise Http404("Address not found.")

        except (
            AddressError,
            ValidationError,
            IntegrityError,
        ) as error:

            add_form_error(form, error)

        else:

            messages.success(
                request,
                "Address updated successfully.",
            )

            return redirect("addresses:list")

    return render(
        request,
        "storefront/addresses/form.html",
        {
            "form": form,
            "address": address,
            "page_title": "Edit address",
            "submit_label": "Save changes",
            "is_edit": True,
        },
    )


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def address_delete(request, pk):

    address = get_address_or_404(
        request.user,
        pk,
    )

    if request.method == "POST":

        try:

            delete_address(
                request.user,
                pk,
            )

        except AddressNotFoundError:

            raise Http404("Address not found.")

        messages.success(
            request,
            "Address deleted successfully.",
        )

        return redirect("addresses:list")

    return render(
        request,
        "storefront/addresses/delete.html",
        {
            "address": address,
        },
    )


@never_cache
@customer_required
@require_POST
def address_set_default(request, pk):

    try:

        set_default_address(
            request.user,
            pk,
        )

    except AddressNotFoundError:

        raise Http404("Address not found.")

    messages.success(
        request,
        "Default shipping address updated.",
    )

    return redirect("addresses:list")