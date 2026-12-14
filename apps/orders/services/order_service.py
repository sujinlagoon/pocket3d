from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.session import is_customer_user
from apps.cart.services import validate_stock
from apps.cart.exceptions import CartError
from apps.checkout.services import calculate_shipping
from ..constants import OrderStatus, PaymentStatus, InventoryStatus, DEFAULT_RESERVATION_MINUTES
from ..exceptions import (InvalidCustomerError, InvalidOrderAddressError, InvalidOrderCartError, InvalidIdempotencyKeyError, OrderNotFoundError, InvalidOrderStateError, PendingOrderExistsError)
from ..models import Order, OrderItem
from .inventory_service import lock_inventory, reserve_inventory, release_order_inventory
User = get_user_model()
ZERO = Decimal('0.00')

def generate_order_number():
    return f'P3D-{timezone.localdate():%Y%m%d}-{uuid4().hex.upper()}'

def normalize_idempotency_key(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidIdempotencyKeyError('Invalid order request key.') from exc

def lock_customer(user):
    if not is_customer_user(user):
        raise InvalidCustomerError('Customer required.')
    user = User.objects.select_for_update().filter(pk=user.pk).first()
    if user is None or not is_customer_user(user):
        raise InvalidCustomerError('Customer unavailable.')
    return user

def get_reservation_minutes():
    value = getattr(settings,'ORDER_RESERVATION_MINUTES',DEFAULT_RESERVATION_MINUTES)
    if isinstance(value,bool) or not isinstance(value,int) or not 1 <= value <= 1440:
        raise ValueError('Invalid reservation duration.')
    return value

@transaction.atomic
def create_order(*, user, address_id, idempotency_key, cod=False, quote=None, cashfree=False):
    user = lock_customer(user)
    key = normalize_idempotency_key(idempotency_key)
    existing = Order.objects.filter(user=user,idempotency_key=key).first()
    if existing is not None:
        return existing
    if Order.objects.filter(user=user,status=OrderStatus.PENDING_PAYMENT).exists():
        raise PendingOrderExistsError('Complete or cancel existing pending order.')
    address = CustomerAddress.objects.select_for_update().filter(pk=address_id,user=user).first()
    if address is None:
        raise InvalidOrderAddressError('Invalid delivery address.')
    cart = Cart.objects.select_for_update().filter(user=user).first()
    items = list(cart.items.select_for_update().order_by('pk')) if cart else []
    if not items:
        raise InvalidOrderCartError('Shopping bag is empty.')
    products, variants = lock_inventory({i.product_id for i in items},{i.variant_id for i in items if i.variant_id})
    subtotal = discount = merchandise = ZERO
    count = 0
    rows = []
    for item in items:
        product = products.get(item.product_id)
        variant = variants.get(item.variant_id)
        if product is None or (item.variant_id and variant is None):
            raise InvalidOrderCartError('Product unavailable.')
        try:
            validate_stock(product,variant,item.quantity)
        except CartError as exc:
            raise InvalidOrderCartError(str(exc)) from exc
        price = variant.effective_price if variant else product.effective_price
        original = variant.price_override if variant and variant.price_override is not None else product.price
        original = max(original,price)
        if price <= ZERO:
            raise InvalidOrderCartError('Invalid price.')
        line = price*item.quantity
        reserved = reserve_inventory(product,variant,item.quantity)
        subtotal += original*item.quantity
        discount += (original-price)*item.quantity
        merchandise += line
        count += item.quantity
        rows.append(OrderItem(product=product,variant=variant,product_name=product.name,product_sku=product.sku,variant_sku=variant.sku if variant else '',color=variant.color if variant else '',size=variant.size if variant else '',material=variant.material if variant else '',fulfillment_type=product.fulfillment_type,quantity=item.quantity,original_unit_price=original,unit_price=price,line_total=line,reserved_quantity=reserved))
    shipping = calculate_shipping(merchandise)
    if settings.CHECKOUT_CURRENCY != 'INR':
        raise InvalidOrderCartError('Unsupported currency.')
    fee = ZERO
    if cod:
        from apps.payments.models import PaymentMethod
        method = PaymentMethod.objects.select_for_update().filter(code='cod', enabled=True).first()
        base = merchandise + shipping
        if method is None or not method.cod_min <= base <= method.cod_max:
            raise InvalidOrderCartError('COD is unavailable for this order.')
        pins = {p.strip() for p in method.cod_pincodes.split(',') if p.strip()}
        if pins and address.postal_code not in pins:
            raise InvalidOrderCartError('COD is unavailable for this PIN code.')
        if not method.cod_made_to_order and any(r.fulfillment_type == 'made_to_order' for r in rows):
            raise InvalidOrderCartError('COD is unavailable for made-to-order products.')
        fee = method.cod_fee
        from apps.payments.cod_service import order_quote
        if quote != order_quote(address.pk, rows, merchandise+shipping+fee):
            raise InvalidOrderCartError('Checkout changed. Review your order and try again.')
    if cashfree:
        from apps.payments.models import PaymentMethod
        from apps.payments.gateways.config import credentials_ready
        if cod or not PaymentMethod.objects.select_for_update().filter(code='cashfree', enabled=True, mode='test').exists() or not credentials_ready('cashfree','test'):
            raise InvalidOrderCartError('Cashfree sandbox unavailable.')
        from apps.payments.cod_service import order_quote
        if quote != order_quote(address.pk, rows, merchandise+shipping):
            raise InvalidOrderCartError('Checkout changed. Review your order.')
    snapshot = {'shipping_'+field:getattr(address,field) for field in ('full_name','phone_number','address_line_1','address_line_2','landmark','city','district','state','postal_code','country')}
    order = Order.objects.create(user=user,order_number=generate_order_number(),idempotency_key=key,currency=settings.CHECKOUT_CURRENCY,subtotal=subtotal,discount=discount,merchandise_total=merchandise,shipping_charge=shipping,total=merchandise+shipping+fee,payment_fee=fee,payment_method="cod" if cod else "cashfree" if cashfree else "",item_count=count,customer_email=user.email,expires_at=timezone.now()+timedelta(minutes=get_reservation_minutes()),**snapshot)
    for row in rows:
        row.order = order
    OrderItem.objects.bulk_create(rows)
    if cashfree:
        from apps.payments.online_models import CheckoutCartSnapshot
        CheckoutCartSnapshot.objects.create(order=order, lines=[{'id': i.pk, 'quantity': i.quantity, 'updated_at': i.updated_at.isoformat()} for i in items])
    if cod:
        order.status = OrderStatus.CONFIRMED
        order.inventory_status = InventoryStatus.COMMITTED
        order.save(update_fields=['status','inventory_status','updated_at'])
        cart.items.filter(pk__in=[i.pk for i in items]).delete()
    return order

@transaction.atomic
def cancel_order(*,user,order_id):
    user = lock_customer(user)
    order = Order.objects.select_for_update().filter(pk=order_id,user=user).first()
    if order is None:
        raise OrderNotFoundError('Order not found.')
    if order.status in (OrderStatus.CANCELLED,OrderStatus.EXPIRED):
        return order
    if order.status != OrderStatus.PENDING_PAYMENT or order.payment_status != PaymentStatus.PENDING:
        raise InvalidOrderStateError('Order cannot be cancelled.')
    if order.payment_method == "cashfree":
        raise InvalidOrderStateError("Check gateway status before cancellation.")
    release_order_inventory(order)
    order.status = OrderStatus.CANCELLED
    order.cancelled_at = timezone.now()
    order.cancellation_reason = 'Cancelled by customer.'
    order.save(update_fields=['status','cancelled_at','cancellation_reason','updated_at'])
    return order

@transaction.atomic
def expire_order(*,order_id):
    order = Order.objects.select_for_update().filter(pk=order_id).first()
    if order is None or order.status != OrderStatus.PENDING_PAYMENT or order.payment_status != PaymentStatus.PENDING or order.expires_at > timezone.now():
        return False
    if order.payment_method == "cashfree":
        return False  # Gateway reconciliation required before releasing stock.
    release_order_inventory(order)
    order.status = OrderStatus.EXPIRED
    order.cancellation_reason = 'Payment window expired.'
    order.save(update_fields=['status','cancellation_reason','updated_at'])
    return True
