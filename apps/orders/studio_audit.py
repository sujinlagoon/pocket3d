from django.conf import settings
from django.db import models
from core.models import TimeStampedModel

class OrderActivity(TimeStampedModel):
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT, related_name='studio_activity')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=32)
    before = models.CharField(max_length=32)
    after = models.CharField(max_length=32)
    class Meta:
        db_table = 'order_activity'
        ordering = ['-created_at', '-pk']
