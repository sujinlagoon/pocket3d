class CheckoutError(Exception):
    pass


class EmptyCartError(CheckoutError):
    pass


class UnavailableCartError(CheckoutError):
    pass


class InvalidShippingAddressError(CheckoutError):
    pass