class OrderError(Exception):
    pass
class InvalidCustomerError(OrderError):
    pass
class InvalidOrderAddressError(OrderError):
    pass
class InvalidOrderCartError(OrderError):
    pass
class OrderNotFoundError(OrderError):
    pass
class InvalidOrderStateError(OrderError):
    pass
class OrderStockError(OrderError):
    pass
class InvalidIdempotencyKeyError(OrderError):
    pass
class PendingOrderExistsError(OrderError):
    pass
