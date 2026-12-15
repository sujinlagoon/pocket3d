from django.contrib import admin
from .models import EmailNotification, Notification


@admin.register(EmailNotification)
class EmailNotificationAdmin(admin.ModelAdmin):
    list_display = ("event_type", "recipient_email", "category", "status", "attempt_count", "created_at")
    list_filter = ("status", "category", "event_type")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "audience", "is_read", "created_at")
    list_filter = ("audience", "is_read", "notification_type")
