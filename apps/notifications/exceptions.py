class NotificationError(Exception):
    """Base exception for notification operations."""


class RateLimitExceededError(NotificationError):
    """Raised when verification email resend exceeds allowed rate limits."""


class InvalidNotificationLinkError(NotificationError):
    """Raised when an internal notification link is invalid."""


class MarketingConsentError(NotificationError):
    """Raised when attempting to send promotional email without consent."""
