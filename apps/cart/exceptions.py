class CartError(Exception):
    """Base exception for cart business rules."""


class CartOwnershipError(CartError):
    """Cart does not belong to the current customer."""


class ProductUnavailableError(CartError):
    """Product is not available for purchase."""


class InvalidVariantError(CartError):
    """Invalid or unavailable product variant."""


class InvalidQuantityError(CartError):
    """Requested quantity is invalid."""


class InsufficientStockError(CartError):
    """Requested quantity exceeds available stock."""


class CartLimitError(CartError):
    """Maximum cart line limit reached."""


class CartItemNotFoundError(CartError):
    """Cart item does not exist in the current cart."""