from uuid import UUID, uuid4

from .constants import CART_SESSION_KEY
from .exceptions import CartOwnershipError
from .models import Cart


def is_customer_user(user):

    return (
        user.is_authenticated
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and user.role == "customer"
    )


def get_guest_token(request):

    value = request.session.get(CART_SESSION_KEY)

    if not value:
        return None

    try:
        return UUID(str(value))

    except (ValueError, TypeError, AttributeError):
        return None


def get_request_cart(request, create=False):

    user = request.user

    if user.is_authenticated:

        if not is_customer_user(user):

            raise CartOwnershipError(
                "Shopping carts are available "
                "for customer accounts only."
            )

        if create:

            cart, _ = Cart.objects.get_or_create(
                user=user,
            )

            return cart

        return Cart.objects.filter(
            user=user,
        ).first()

    token = get_guest_token(request)

    if token:

        cart = Cart.objects.filter(
            guest_token=token,
            user__isnull=True,
        ).first()

        if cart:
            return cart

    if not create:
        return None

    token = uuid4()

    cart = Cart.objects.create(
        guest_token=token,
    )

    request.session[CART_SESSION_KEY] = str(token)

    return cart


def clear_guest_token(request):

    request.session.pop(
        CART_SESSION_KEY,
        None,
    )