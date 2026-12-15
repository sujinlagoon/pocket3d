class PromotionError(Exception):
    """Base error for marketing and promotion operations."""


class CouponValidationError(PromotionError):
    """Raised when a coupon cannot be applied or used."""


class CouponInUseError(PromotionError):
    """Raised when attempting to destructively delete a referenced coupon."""
