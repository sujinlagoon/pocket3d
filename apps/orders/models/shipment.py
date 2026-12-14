from django.db import models
from core.models import TimeStampedModel

class Shipment(TimeStampedModel):
    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT, related_name="shipment")
    courier = models.CharField(max_length=100)
    awb = models.CharField(max_length=100)
    tracking_url = models.URLField(max_length=500, blank=True)
    dispatched_at = models.DateTimeField()
    class Meta:
        db_table = "order_shipments"
