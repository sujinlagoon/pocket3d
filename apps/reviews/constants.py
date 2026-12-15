from django.db import models


MIN_RATING = 1
MAX_RATING = 5
MAX_REVIEW_IMAGES = 4
MAX_REVIEW_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_REVIEW_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class ReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class ReviewAuditAction(models.TextChoices):
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    RESPONSE_UPDATED = "response_updated", "Merchant response updated"
    CUSTOMER_EDITED = "customer_edited", "Edited by customer"
