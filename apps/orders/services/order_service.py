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
from apps.cms.constants import ConsentSource
from apps.cms.selectors import get_checkout_legal_pages
from apps.cms.services import (
    get_business_settings,
    get_effective_currency,
    record_policy_acceptances,
)
from apps.cms.tax import calculate_order_tax
from apps.promotions.exceptions import CouponValidationError
from apps.promotions.models import Coupon
from apps.promotions.services import (
    create_coupon_redemption,
    evaluate_coupon,
    release_coupon_redemption,
)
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
    coupon = None
    if cart.applied_coupon_id is not None:
        coupon = Coupon.objects.select_for_update().filter(pk=cart.applied_coupon_id).first()
        if coupon is None:
            raise InvalidOrderCartError('Applied coupon is no longer available.')
    products, variants = lock_inventory({i.product_id for i in items},{i.variant_id for i in items if i.variant_id})
    subtotal = product_discount = pre_coupon_merchandise = ZERO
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
        product_discount += (original-price)*item.quantity
        pre_coupon_merchandise += line
        count += item.quantity
        rows.append(OrderItem(product=product,variant=variant,product_name=product.name,product_sku=product.sku,variant_sku=variant.sku if variant else '',color=variant.color if variant else '',size=variant.size if variant else '',material=variant.material if variant else '',fulfillment_type=product.fulfillment_type,quantity=item.quantity,original_unit_price=original,unit_price=price,line_total=line,reserved_quantity=reserved))
    coupon_discount = ZERO
    coupon_code = ''
    if coupon is not None:
        try:
            evaluation = evaluate_coupon(coupon, rows, user=user, enforce_customer=True)
        except CouponValidationError as exc:
            raise InvalidOrderCartError(str(exc)) from exc
        coupon_discount = evaluation.discount_amount
        coupon_code = coupon.code
    merchandise = max(ZERO, pre_coupon_merchandise - coupon_discount)
    discount = product_discount + coupon_discount
    shipping = calculate_shipping(merchandise)
    biz = get_business_settings()
    currency = get_effective_currency(biz)
    if currency != 'INR':
        raise InvalidOrderCartError('Unsupported currency.')
    tax_result = calculate_order_tax(
        business_settings=biz,
        items=rows,
        coupon_discount=coupon_discount,
        shipping_charge=shipping,
        place_of_supply=address.state,
    )
    if tax_result.tax_enabled and tax_result.lines:
        for row, line_tax in zip(rows, tax_result.lines):
            row.hsn_code = line_tax.hsn_code
            row.gst_rate = line_tax.gst_rate
            row.taxable_value = line_tax.taxable_value
            row.cgst_amount = line_tax.cgst_amount
            row.sgst_amount = line_tax.sgst_amount
            row.igst_amount = line_tax.igst_amount
            row.tax_amount = line_tax.tax_amount
    tax_mode = tax_result.tax_pricing_mode if tax_result.tax_enabled else ''
    fee = ZERO
    if cod:
        from apps.payments.models import PaymentMethod
        method = PaymentMethod.objects.select_for_update().filter(code='cod', enabled=True).first()
        base = merchandise + shipping + tax_result.tax_added_to_total
        if method is None or not method.cod_min <= base <= method.cod_max:
            raise InvalidOrderCartError('COD is unavailable for this order.')
        pins = {p.strip() for p in method.cod_pincodes.split(',') if p.strip()}
        if pins and address.postal_code not in pins:
            raise InvalidOrderCartError('COD is unavailable for this PIN code.')
        if not method.cod_made_to_order and any(r.fulfillment_type == 'made_to_order' for r in rows):
            raise InvalidOrderCartError('COD is unavailable for made-to-order products.')
        fee = method.cod_fee
        from apps.payments.cod_service import order_quote
        if quote != order_quote(address.pk, rows, base+fee, coupon_code=coupon_code, tax_mode=tax_mode, tax_amount=tax_result.tax_amount):
            raise InvalidOrderCartError('Checkout changed. Review your order and try again.')
    if cashfree:
        from apps.payments.models import PaymentMethod
        from apps.payments.gateways.config import credentials_ready
        method = PaymentMethod.objects.select_for_update().filter(code='cashfree', enabled=True).first()
        if (
            cod
            or method is None
            or not credentials_ready('cashfree', method.mode)
        ):
            raise InvalidOrderCartError('Cashfree checkout unavailable.')
        from apps.payments.cod_service import order_quote
        if quote != order_quote(address.pk, rows, merchandise+shipping+tax_result.tax_added_to_total, coupon_code=coupon_code, tax_mode=tax_mode, tax_amount=tax_result.tax_amount):
            raise InvalidOrderCartError('Checkout changed. Review your order.')
    total = merchandise + shipping + fee + tax_result.tax_added_to_total
    if total <= ZERO:
        raise InvalidOrderCartError('Orders with ₹0.00 payable total are not supported. Adjust your bag or remove the coupon.')
    snapshot = {'shipping_'+field:getattr(address,field) for field in ('full_name','phone_number','address_line_1','address_line_2','landmark','city','district','state','postal_code','country')}
    order = Order.objects.create(
        user=user,
        order_number=generate_order_number(),
        idempotency_key=key,
        currency=currency,
        subtotal=subtotal,
        product_discount=product_discount,
        coupon_discount=coupon_discount,
        discount=discount,
        merchandise_total=merchandise,
        shipping_charge=shipping,
        total=total,
        payment_fee=fee,
        tax_enabled=tax_result.tax_enabled,
        tax_pricing_mode=tax_result.tax_pricing_mode if tax_result.tax_enabled else '',
        place_of_supply=tax_result.place_of_supply if tax_result.tax_enabled else '',
        seller_legal_name=tax_result.seller_legal_name if tax_result.tax_enabled else '',
        seller_gstin=tax_result.seller_gstin if tax_result.tax_enabled else '',
        seller_state=tax_result.seller_state if tax_result.tax_enabled else '',
        taxable_value=tax_result.taxable_value,
        cgst_amount=tax_result.cgst_amount,
        sgst_amount=tax_result.sgst_amount,
        igst_amount=tax_result.igst_amount,
        tax_amount=tax_result.tax_amount,
        payment_method="cod" if cod else "cashfree" if cashfree else "",
        item_count=count,
        customer_email=user.email,
        expires_at=timezone.now()+timedelta(minutes=get_reservation_minutes()),
        coupon=coupon,
        coupon_code=coupon.code if coupon else '',
        coupon_name=coupon.name if coupon else '',
        coupon_discount_type=coupon.discount_type if coupon else '',
        coupon_discount_value=coupon.discount_value if coupon else None,
        **snapshot,
    )
    for row in rows:
        row.order = order
    OrderItem.objects.bulk_create(rows)
    legal_pages = get_checkout_legal_pages()
    if legal_pages and biz.require_legal_consent:
        record_policy_acceptances(
            user=user,
            pages=legal_pages,
            source=ConsentSource.CHECKOUT,
            order=order,
        )
    if coupon is not None:
        create_coupon_redemption(
            order=order,
            coupon=coupon,
            discount_amount=coupon_discount,
            redeemed=bool(cod),
        )
    if cashfree:
        from apps.payments.online_models import CheckoutCartSnapshot
        CheckoutCartSnapshot.objects.create(order=order, lines=[{'id': i.pk, 'quantity': i.quantity, 'updated_at': i.updated_at.isoformat()} for i in items])
    if cod:
        order.status = OrderStatus.CONFIRMED
        order.inventory_status = InventoryStatus.COMMITTED
        order.save(update_fields=['status','inventory_status','updated_at'])
        if order.tax_enabled:
            from ..invoice_service import issue_tax_invoice_for_order
            issue_tax_invoice_for_order(order)
        cart.items.filter(pk__in=[i.pk for i in items]).delete()
        if cart.applied_coupon_id is not None:
            cart.applied_coupon = None
            cart.save(update_fields=['applied_coupon', 'updated_at'])
    from apps.notifications.events import notify_order_confirmed, notify_order_placed
    notify_order_placed(order)
    if cod:
        notify_order_confirmed(order)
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
    release_coupon_redemption(order)
    order.status = OrderStatus.CANCELLED
    order.cancelled_at = timezone.now()
    order.cancellation_reason = 'Cancelled by customer.'
    order.save(update_fields=['status','cancelled_at','cancellation_reason','updated_at'])
    from apps.notifications.events import notify_order_cancelled
    notify_order_cancelled(order)
    return order

@transaction.atomic
def expire_order(*,order_id):
    order = Order.objects.select_for_update().filter(pk=order_id).first()
    if order is None or order.status != OrderStatus.PENDING_PAYMENT or order.payment_status != PaymentStatus.PENDING or order.expires_at > timezone.now():
        return False
    if order.payment_method in ("cashfree", "razorpay") and order.payment_attempts.exists():
        return False  # Gateway reconciliation required before releasing stock for existing attempt.
    release_order_inventory(order)
    release_coupon_redemption(order)
    order.status = OrderStatus.EXPIRED
    order.cancellation_reason = 'Payment window expired.'
    order.save(update_fields=['status','cancellation_reason','updated_at'])
    from apps.notifications.events import notify_payment_expired
    notify_payment_expired(order)
    return True
