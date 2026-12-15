class ReviewError(Exception):
    """Base exception for review operations."""


class ReviewEligibilityError(ReviewError):
    """Raised when a customer is not eligible to review a product."""


class DuplicateReviewError(ReviewError):
    """Raised when a customer already reviewed the product."""


class ReviewOwnershipError(ReviewError):
    """Raised when a user attempts to access or modify another user's review."""


class ReviewModerationError(ReviewError):
    """Raised when moderation state rules prevent an action."""
