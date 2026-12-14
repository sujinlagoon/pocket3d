from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .constants import (
    MAX_ADDRESSES_PER_CUSTOMER,
    DEFAULT_COUNTRY,
)

from .exceptions import (
    AddressLimitError,
    AddressNotFoundError,
)

from .models import CustomerAddress

from .selectors import is_address_customer


User = get_user_model()


ADDRESS_FIELDS = (
    "full_name",
    "phone_number",
    "address_type",
    "address_line_1",
    "address_line_2",
    "landmark",
    "city",
    "district",
    "state",
    "postal_code",
)


def lock_customer(user):

    if not is_address_customer(user):

        raise PermissionDenied(
            "A customer account is required."
        )

    locked_user = (
        User.objects
        .select_for_update()
        .get(pk=user.pk)
    )

    if not is_address_customer(locked_user):

        raise PermissionDenied(
            "A customer account is required."
        )

    return locked_user


def get_owned_address(user, address_id):

    address = (
        CustomerAddress.objects
        .select_for_update()
        .filter(
            user=user,
            pk=address_id,
        )
        .first()
    )

    if address is None:

        raise AddressNotFoundError(
            "Address not found."
        )

    return address


def clear_default_address(user):

    CustomerAddress.objects.filter(
        user=user,
        default_owner=user.pk,
    ).update(
        default_owner=None,
        updated_at=timezone.now(),
    )


def apply_form_data(address, form):

    for field in ADDRESS_FIELDS:

        setattr(
            address,
            field,
            form.cleaned_data[field],
        )

    address.country = DEFAULT_COUNTRY

    return address


@transaction.atomic
def create_address(user, form):

    user = lock_customer(user)

    address_count = (
        CustomerAddress.objects
        .filter(user=user)
        .count()
    )

    if address_count >= MAX_ADDRESSES_PER_CUSTOMER:

        raise AddressLimitError(
            "You can save a maximum of "
            f"{MAX_ADDRESSES_PER_CUSTOMER} addresses."
        )

    has_default = CustomerAddress.objects.filter(
        user=user,
        default_owner=user.pk,
    ).exists()

    make_default = (
        not has_default
        or form.cleaned_data.get("make_default", False)
    )

    if make_default:

        clear_default_address(user)

    address = CustomerAddress(
        user=user,
        default_owner=user.pk if make_default else None,
    )

    apply_form_data(address, form)

    address.full_clean()

    address.save()

    return address


@transaction.atomic
def update_address(user, address_id, form):

    user = lock_customer(user)

    address = get_owned_address(
        user,
        address_id,
    )

    make_default = (
        address.is_default
        or form.cleaned_data.get("make_default", False)
    )

    if make_default:

        clear_default_address(user)

        address.default_owner = user.pk

    apply_form_data(address, form)

    address.full_clean()

    address.save()

    return address


@transaction.atomic
def set_default_address(user, address_id):

    user = lock_customer(user)

    address = get_owned_address(
        user,
        address_id,
    )

    if address.is_default:

        return address

    clear_default_address(user)

    address.default_owner = user.pk

    address.full_clean()

    address.save(
        update_fields=[
            "default_owner",
            "updated_at",
        ]
    )

    return address


@transaction.atomic
def delete_address(user, address_id):

    user = lock_customer(user)

    address = get_owned_address(
        user,
        address_id,
    )

    was_default = address.is_default

    address.delete()

    if was_default:

        replacement = (
            CustomerAddress.objects
            .select_for_update()
            .filter(user=user)
            .order_by(
                "-created_at",
                "-pk",
            )
            .first()
        )

        if replacement is not None:

            replacement.default_owner = user.pk

            replacement.full_clean()

            replacement.save(
                update_fields=[
                    "default_owner",
                    "updated_at",
                ]
            )