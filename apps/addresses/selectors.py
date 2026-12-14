from django.db.models import F

from .models import CustomerAddress


def is_address_customer(user):

    return (
        user.is_authenticated
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and user.role == "customer"
    )


def get_customer_addresses(user):

    if not is_address_customer(user):

        return CustomerAddress.objects.none()

    return (
        CustomerAddress.objects
        .filter(user=user)
        .order_by(
            F("default_owner").desc(nulls_last=True),
            "-created_at",
            "-pk",
        )
    )


def get_customer_address(user, address_id):

    return get_customer_addresses(user).filter(
        pk=address_id
    ).first()


def get_default_address(user):

    if not is_address_customer(user):

        return None

    return CustomerAddress.objects.filter(
        user=user,
        default_owner=user.pk,
    ).first()


def get_address_count(user):

    return get_customer_addresses(user).count()