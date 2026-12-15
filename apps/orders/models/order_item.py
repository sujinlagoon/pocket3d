from decimal import Decimal
from django.db import models
from django.db.models import F, Q
from core.models import TimeStampedModel
from apps.catalog.constants import FulfillmentType
from apps.cart.constants import MAX_ITEM_QUANTITY
class OrderItem(TimeStampedModel):
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT, related_name='items')
    product = models.ForeignKey('catalog.Product', on_delete=models.PROTECT, related_name='order_items')
    variant = models.ForeignKey('catalog.ProductVariant', on_delete=models.PROTECT, related_name='order_items', null=True, blank=True)
    product_name = models.CharField(max_length=200)
    product_sku = models.CharField(max_length=50)
    variant_sku = models.CharField(max_length=60, blank=True)
    color = models.CharField(max_length=50, blank=True)
    size = models.CharField(max_length=50, blank=True)
    material = models.CharField(max_length=20, blank=True)
    fulfillment_type = models.CharField(max_length=20, choices=FulfillmentType.choices)
    quantity = models.PositiveIntegerField()
    original_unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=18, decimal_places=2)
    reserved_quantity = models.PositiveIntegerField(default=0)
    hsn_code = models.CharField(max_length=8, blank=True, default="")
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    taxable_value = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    cgst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    igst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    class Meta:
        db_table = 'order_items'
        ordering = ['pk']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1, quantity__lte=MAX_ITEM_QUANTITY, unit_price__gt=0, original_unit_price__gte=F('unit_price'), reserved_quantity__lte=F('quantity')), name='order_item_valid_values'),
            models.CheckConstraint(condition=Q(line_total=F('unit_price')*F('quantity')), name='order_item_valid_total'),
            models.CheckConstraint(condition=Q(fulfillment_type=FulfillmentType.READY_STOCK,reserved_quantity=F('quantity'))|Q(fulfillment_type=FulfillmentType.MADE_TO_ORDER,reserved_quantity=0), name='order_item_valid_reservation'),
        ]
    def __str__(self):
        return f'{self.product_name} x {self.quantity}'
