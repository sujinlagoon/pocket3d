from django.db import models


DEFAULT_MAX_ATTEMPTS = 5
RETRY_BACKOFF_MINUTES = (1, 5, 15, 30, 60)


class NotificationCategory(models.TextChoices):
    TRANSACTIONAL = "transactional", "Transactional"
    SECURITY = "security", "Account Security"
    PROMOTIONAL = "promotional", "Promotional"


class DeliveryStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    RETRYING = "retrying", "Retrying"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"


class NotificationAudience(models.TextChoices):
    CUSTOMER = "customer", "Customer"
    STAFF = "staff", "Staff"
