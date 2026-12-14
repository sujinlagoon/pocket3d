from django.db import models


class ProductStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    ARCHIVED = "archived", "Archived"


class FulfillmentType(models.TextChoices):
    READY_STOCK = "ready_stock", "Ready Stock"
    MADE_TO_ORDER = "made_to_order", "Made to Order"


class MaterialType(models.TextChoices):
    PLA = "pla", "PLA"
    PLA_PLUS = "pla_plus", "PLA+"
    PETG = "petg", "PETG"
    ABS = "abs", "ABS"
    TPU = "tpu", "TPU"
    ASA = "asa", "ASA"
    OTHER = "other", "Other"