from django.contrib import admin
from .models import ProductReview, ReviewImage, ReviewModerationAudit


@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "rating", "status", "is_verified_purchase", "created_at")
    list_filter = ("status", "rating", "is_verified_purchase")


@admin.register(ReviewImage)
class ReviewImageAdmin(admin.ModelAdmin):
    list_display = ("review", "sort_order", "created_at")


@admin.register(ReviewModerationAudit)
class ReviewModerationAuditAdmin(admin.ModelAdmin):
    list_display = ("review", "actor", "action", "previous_status", "new_status", "created_at")
