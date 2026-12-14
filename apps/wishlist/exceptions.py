class WishlistError(Exception):
    pass


class WishlistProductUnavailableError(WishlistError):
    pass


class WishlistItemNotFoundError(WishlistError):
    pass


class WishlistVariantRequiredError(WishlistError):
    pass


class WishlistLimitError(WishlistError):
    pass