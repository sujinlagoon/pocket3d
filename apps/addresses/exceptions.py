class AddressError(Exception):
    pass


class AddressLimitError(AddressError):
    pass


class AddressNotFoundError(AddressError):
    pass