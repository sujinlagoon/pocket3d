from django.db import connection
from django.db.models import F
from django.utils import timezone
from apps.catalog.constants import FulfillmentType
from apps.catalog.models import Product, ProductVariant
from ..constants import InventoryStatus
from ..exceptions import OrderStockError, InvalidOrderStateError

def require_transaction():
    if not connection.in_atomic_block:
        raise RuntimeError('Inventory operations require an atomic transaction.')

def lock_inventory(product_ids, variant_ids):
    require_transaction()
    return ({p.pk:p for p in Product.objects.select_for_update().filter(pk__in=product_ids).order_by('pk')}, {v.pk:v for v in ProductVariant.objects.select_for_update().filter(pk__in=variant_ids).order_by('pk')})

def reserve_inventory(product, variant, quantity):
    require_transaction()
    if product.fulfillment_type == FulfillmentType.MADE_TO_ORDER:
        return 0
    model, pk = (ProductVariant, variant.pk) if variant else (Product, product.pk)
    current = variant.stock_quantity if variant else product.stock_quantity
    if model.objects.filter(pk=pk, stock_quantity__gte=quantity).update(stock_quantity=F('stock_quantity')-quantity, updated_at=timezone.now()) != 1:
        raise OrderStockError('Insufficient stock.')
    remaining = current - quantity
    if remaining <= product.low_stock_threshold:
        from apps.notifications.events import notify_low_stock
        notify_low_stock(product, variant, remaining)
    return quantity

def release_order_inventory(order):
    require_transaction()
    if order.inventory_status == InventoryStatus.RELEASED:
        return False
    if order.inventory_status != InventoryStatus.RESERVED:
        raise InvalidOrderStateError('Inventory is not reserved.')
    items = list(order.items.all())
    lock_inventory({i.product_id for i in items}, {i.variant_id for i in items if i.variant_id})
    for item in items:
        if item.reserved_quantity:
            model, pk = (ProductVariant,item.variant_id) if item.variant_id else (Product,item.product_id)
            if model.objects.filter(pk=pk).update(stock_quantity=F('stock_quantity')+item.reserved_quantity, updated_at=timezone.now()) != 1:
                raise OrderStockError('Inventory missing.')
    order.inventory_status = InventoryStatus.RELEASED
    order.inventory_released_at = timezone.now()
    order.save(update_fields=['inventory_status','inventory_released_at','updated_at'])
    return True


def restore_committed_inventory(order):
    # Caller holds the order row lock in the same transaction.
    require_transaction()
    if order.inventory_status != InventoryStatus.COMMITTED:
        raise InvalidOrderStateError('Inventory is not committed.')
    items = list(order.items.all())
    lock_inventory({i.product_id for i in items}, {i.variant_id for i in items if i.variant_id})
    for item in items:
        if item.reserved_quantity:
            model, pk = (ProductVariant, item.variant_id) if item.variant_id else (Product, item.product_id)
            if model.objects.filter(pk=pk).update(stock_quantity=F('stock_quantity')+item.reserved_quantity, updated_at=timezone.now()) != 1:
                raise OrderStockError('Inventory missing.')
    order.inventory_status = InventoryStatus.RELEASED
    order.inventory_released_at = timezone.now()
    order.save(update_fields=['inventory_status', 'inventory_released_at', 'updated_at'])
