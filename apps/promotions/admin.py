from django.contrib import admin
from .models import Coupon, CouponRedemption, PromotionalBanner


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "discount_type", "discount_value", "is_active", "starts_at", "expires_at")
    search_fields = ("code", "name")


@admin.register(CouponRedemption)
class CouponRedemptionAdmin(admin.ModelAdmin):
    list_display = ("coupon_code", "order", "user", "discount_amount", "status", "created_at")


@admin.register(PromotionalBanner)
class PromotionalBannerAdmin(admin.ModelAdmin):
    list_display = ("title", "location", "display_priority", "is_active", "starts_at", "ends_at")
