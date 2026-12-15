import csv
from io import BytesIO
from apps.catalog.inventory import with_inventory
from datetime import timedelta, date, datetime, time
from decimal import Decimal
from django.db.models import Avg, Sum, Count, F, Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from apps.orders.studio_views import access
from apps.orders.models import Order, OrderItem
from apps.catalog.models import Product
from apps.promotions.constants import RedemptionStatus
from apps.promotions.models import CouponRedemption
from apps.accounts.studio_selectors import get_customer_segmentation_summary
from apps.reviews.constants import ReviewStatus
from apps.reviews.models import ProductReview


@never_cache
@access()
@require_safe
def analytics(request):
    today = timezone.localdate()
    try:
        end = date.fromisoformat(request.GET.get('end', today.isoformat()))
        start = date.fromisoformat(request.GET.get('start', (end-timedelta(days=29)).isoformat()))
        if not 0 <= (end-start).days <= 366: raise ValueError
    except ValueError:
        return HttpResponseBadRequest('Choose a valid date range of up to 367 days.')
    preset = request.GET.get('period')
    if preset in ('today','week','month','year'):
        end = today
        start = {'today':today,'week':today-timedelta(days=today.weekday()),'month':today.replace(day=1),'year':today.replace(month=1,day=1)}[preset]
    tz = timezone.get_current_timezone()
    lower = timezone.make_aware(datetime.combine(start, time.min), tz)
    upper = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz)
    orders = Order.objects.filter(created_at__gte=lower, created_at__lt=upper)
    paid_filter = Q(payment_status='paid', status__in=['confirmed', 'processing', 'shipped', 'delivered'])
    cod_due_filter = Q(payment_method='cod', payment_status='pending', status__in=['confirmed', 'processing', 'shipped', 'delivered'])
    paid = orders.filter(paid_filter)
    items = OrderItem.objects.filter(order__in=paid)
    zero = Decimal('0.00')

    order_agg = orders.aggregate(
        order_count=Count('pk'),
        paid_count=Count('pk', filter=paid_filter),
        revenue=Sum('total', filter=paid_filter),
        merchandise=Sum('merchandise_total', filter=paid_filter),
        refunds=Sum('total', filter=Q(payment_status='refunded')),
        due=Sum('total', filter=cod_due_filter),
        cancelled=Count('pk', filter=Q(status='cancelled')),
        customers=Count('user_id', filter=paid_filter, distinct=True),
        coupon_paid_count=Count('pk', filter=paid_filter & Q(coupon__isnull=False)),
        coupon_paid_revenue=Sum('total', filter=paid_filter & Q(coupon__isnull=False)),
        coupon_paid_discounts=Sum('coupon_discount', filter=paid_filter & Q(coupon__isnull=False)),
        coupon_cod_due_count=Count('pk', filter=cod_due_filter & Q(coupon__isnull=False)),
        coupon_cod_due_revenue=Sum('total', filter=cod_due_filter & Q(coupon__isnull=False)),
        coupon_pending_count=Count('pk', filter=Q(coupon__isnull=False, status='pending_payment')),
        coupon_pending_value=Sum('total', filter=Q(coupon__isnull=False, status='pending_payment')),
        coupon_cancelled_count=Count('pk', filter=Q(coupon__isnull=False, status='cancelled')),
        coupon_cancelled_value=Sum('total', filter=Q(coupon__isnull=False, status='cancelled')),
        coupon_refunded_count=Count('pk', filter=Q(coupon__isnull=False, payment_status='refunded')),
        coupon_refunded_value=Sum('total', filter=Q(coupon__isnull=False, payment_status='refunded')),
    )

    revenue = order_agg['revenue'] or zero
    merchandise = order_agg['merchandise'] or zero
    refunds = order_agg['refunds'] or zero
    due = order_agg['due'] or zero
    methods = list(paid.values('payment_method').annotate(amount=Sum('total'), count=Count('pk')).order_by('payment_method'))
    best = list(items.values('product_name','variant_sku').annotate(units=Sum('quantity'), amount=Sum('line_total')).order_by('-units','product_name')[:20])
    categories = list(items.values('product__category__name').annotate(amount=Sum('line_total')).order_by('-amount'))
    daily_totals = {}
    for created, amount in paid.values_list('created_at', 'total').iterator(chunk_size=500):
        day = timezone.localtime(created, tz).date()
        daily_totals[day] = daily_totals.get(day, zero) + amount
    daily = [{'created_at__date': day, 'amount': amount} for day, amount in sorted(daily_totals.items())]
    cost = zero; missing = 0
    for item in items.select_related('product__print_specification').iterator(chunk_size=500):
        spec = getattr(item.product,'print_specification',None)
        if spec is None: missing += item.quantity
        else: cost += spec.manufacturing_cost * item.quantity

    # Marketing and coupon analytics (date-filtered on order cohort)
    redemption_agg = CouponRedemption.objects.filter(order__in=orders).aggregate(
        completed=Count('pk', filter=Q(status=RedemptionStatus.REDEEMED)),
        reserved=Count('pk', filter=Q(status=RedemptionStatus.RESERVED)),
        released=Count('pk', filter=Q(status=RedemptionStatus.RELEASED)),
        total_discounts=Sum('discount_amount', filter=Q(status=RedemptionStatus.REDEEMED)),
    )
    coupon_completed_count = redemption_agg['completed'] or 0
    coupon_reserved_count = redemption_agg['reserved'] or 0
    coupon_released_count = redemption_agg['released'] or 0

    coupon_paid_count = order_agg['coupon_paid_count'] or 0
    coupon_paid_revenue = order_agg['coupon_paid_revenue'] or zero
    coupon_paid_discounts = order_agg['coupon_paid_discounts'] or zero
    coupon_cod_due_count = order_agg['coupon_cod_due_count'] or 0
    coupon_cod_due_revenue = order_agg['coupon_cod_due_revenue'] or zero
    coupon_pending_count = order_agg['coupon_pending_count'] or 0
    coupon_pending_value = order_agg['coupon_pending_value'] or zero
    coupon_cancelled_count = order_agg['coupon_cancelled_count'] or 0
    coupon_cancelled_value = order_agg['coupon_cancelled_value'] or zero
    coupon_refunded_count = order_agg['coupon_refunded_count'] or 0
    coupon_refunded_value = order_agg['coupon_refunded_value'] or zero
    coupon_total_discounts = redemption_agg['total_discounts'] or zero
    popular_coupons = list(
        orders.filter(coupon__isnull=False)
        .values('coupon_code')
        .annotate(
            completed_redemptions=Count('pk', filter=Q(coupon_redemption__status=RedemptionStatus.REDEEMED)),
            reserved_count=Count('pk', filter=Q(coupon_redemption__status=RedemptionStatus.RESERVED)),
            paid_orders=Count('pk', filter=paid_filter),
            paid_revenue=Sum('total', filter=paid_filter),
            redeemed_discount=Sum('coupon_discount', filter=Q(coupon_redemption__status=RedemptionStatus.REDEEMED)),
            cancelled_count=Count('pk', filter=Q(status='cancelled')),
            refunded_count=Count('pk', filter=Q(payment_status='refunded')),
        )
        .filter(completed_redemptions__gt=0)
        .order_by('-completed_redemptions', '-paid_revenue', 'coupon_code')[:20]
    )
    for row in popular_coupons:
        row['paid_revenue'] = row['paid_revenue'] or zero
        row['redeemed_discount'] = row['redeemed_discount'] or zero

    # Product review analytics
    cohort_reviews = ProductReview.objects.filter(created_at__gte=lower, created_at__lt=upper)
    review_counts = ProductReview.objects.aggregate(
        total=Count('pk'),
        pending=Count('pk', filter=Q(status=ReviewStatus.PENDING)),
        approved=Count('pk', filter=Q(status=ReviewStatus.APPROVED)),
        rejected=Count('pk', filter=Q(status=ReviewStatus.REJECTED)),
        avg_rating=Avg('rating', filter=Q(status=ReviewStatus.APPROVED)),
    )
    review_cohort_count = cohort_reviews.count()
    review_avg_rating = (
        Decimal(str(review_counts['avg_rating'])).quantize(Decimal('0.01'))
        if review_counts['avg_rating'] is not None
        else Decimal('0.00')
    )
    product_rating_summary = list(
        ProductReview.objects.filter(status=ReviewStatus.APPROVED)
        .values('product__name', 'product__sku')
        .annotate(
            review_count=Count('pk'),
            avg_rating=Avg('rating'),
        )
        .order_by('-review_count', '-avg_rating', 'product__name')[:20]
    )
    for row in product_rating_summary:
        row['avg_rating'] = Decimal(str(row['avg_rating'])).quantize(Decimal('0.01'))

    context = dict(
        start=start,
        end=end,
        revenue=revenue,
        merchandise=merchandise,
        refunds=refunds,
        due=due,
        order_count=order_agg['order_count'] or 0,
        paid_count=order_agg['paid_count'] or 0,
        cancelled=order_agg['cancelled'] or 0,
        customers=order_agg['customers'] or 0,
        methods=methods,
        best=best,
        categories=categories,
        daily=daily,
        cost=cost,
        missing=missing,
        profit=None if missing else merchandise-cost,
        coupon_completed_count=coupon_completed_count,
        coupon_reserved_count=coupon_reserved_count,
        coupon_released_count=coupon_released_count,
        coupon_paid_count=coupon_paid_count,
        coupon_paid_revenue=coupon_paid_revenue,
        coupon_paid_discounts=coupon_paid_discounts,
        coupon_cod_due_count=coupon_cod_due_count,
        coupon_cod_due_revenue=coupon_cod_due_revenue,
        coupon_pending_count=coupon_pending_count,
        coupon_pending_value=coupon_pending_value,
        coupon_cancelled_count=coupon_cancelled_count,
        coupon_cancelled_value=coupon_cancelled_value,
        coupon_refunded_count=coupon_refunded_count,
        coupon_refunded_value=coupon_refunded_value,
        coupon_total_discounts=coupon_total_discounts,
        popular_coupons=popular_coupons,
        review_total_count=review_counts['total'],
        review_pending_count=review_counts['pending'],
        review_approved_count=review_counts['approved'],
        review_rejected_count=review_counts['rejected'],
        review_cohort_count=review_cohort_count,
        review_avg_rating=review_avg_rating,
        product_rating_summary=product_rating_summary,
        customer_segments=get_customer_segmentation_summary(),
    )
    inventory = []
    for product in with_inventory(Product.objects.filter(status='active',category__is_active=True).filter(Q(category__parent__isnull=True)|Q(category__parent__is_active=True))).prefetch_related('variants').order_by('name','pk'):
        for variant in ([v for v in product.variants.all() if v.is_active] if product.has_variants else [None]):
            quantity = variant.stock_quantity if variant else product.stock_quantity
            state = 'Made to order' if product.fulfillment_type == 'made_to_order' else ('Out of stock' if quantity == 0 else 'Low stock' if quantity <= product.low_stock_threshold else 'In stock')
            inventory.append(dict(name=product.name,sku=variant.sku if variant else product.sku,quantity=quantity,state=state))
        if product.has_variants and not product.has_active_variants:
            inventory.append(dict(name=product.name,sku=product.sku,quantity=0,state='No active variants'))
    peak = max([r['amount'] for r in daily]+[Decimal('1')])
    for row in daily:
        row['percent'] = int(row['amount'] * 100 / peak)
    context.update(inventory=inventory,low_count=sum(r['state']=='Low stock' for r in inventory),out_count=sum(r['state']=='Out of stock' for r in inventory))

    export_fields = [
        'order_number',
        'created_at',
        'payment_method',
        'status',
        'payment_status',
        'total',
        'subtotal',
        'product_discount',
        'coupon_code',
        'coupon_discount',
        'coupon_redemption__status',
    ]
    export_headers = [
        'Order reference',
        'Created date',
        'Method',
        'Status',
        'Payment status',
        'Total INR',
        'Subtotal INR',
        'Product discount INR',
        'Coupon code',
        'Coupon discount INR',
        'Coupon redemption status',
    ]

    if request.GET.get('export') == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook(); ws = wb.active; ws.title = 'Orders'
        ws.append(export_headers)
        for row in orders.order_by('pk').values_list(*export_fields).iterator(chunk_size=500):
            ws.append([row[0],timezone.localtime(row[1]).isoformat(),*row[2:-1], row[-1] or ''])
        inv = wb.create_sheet('Current inventory'); inv.append(['Product','SKU','Quantity','Status'])
        for row in inventory:
            inv.append([row['name'],row['sku'],row['quantity'],row['state']])
        coupons_sheet = wb.create_sheet('Coupons')
        coupons_sheet.append([
            'Coupon code',
            'Completed redemptions',
            'Reserved',
            'Paid orders',
            'Paid revenue INR',
            'Redeemed discounts INR',
            'Cancelled orders',
            'Refunded orders',
        ])
        for row in popular_coupons:
            coupons_sheet.append([
                row['coupon_code'],
                row['completed_redemptions'],
                row['reserved_count'],
                row['paid_orders'],
                row['paid_revenue'],
                row['redeemed_discount'],
                row['cancelled_count'],
                row['refunded_count'],
            ])
        reviews_sheet = wb.create_sheet('Reviews')
        reviews_sheet.append(['Product', 'SKU', 'Approved reviews', 'Average rating'])
        for row in product_rating_summary:
            reviews_sheet.append([
                row['product__name'],
                row['product__sku'],
                row['review_count'],
                row['avg_rating'],
            ])
        summary = wb.create_sheet('Summary'); summary.append(['Metric','Value'])
        for label,value in [
            ('Paid order value',revenue),
            ('Refunded order value',refunds),
            ('COD outstanding',due),
            ('Known estimated cost',cost),
            ('Missing cost units',missing),
            ('Estimated merchandise margin',context['profit']),
            ('Completed coupon redemptions', coupon_completed_count),
            ('Reserved coupon usages', coupon_reserved_count),
            ('Paid coupon order revenue', coupon_paid_revenue),
            ('Paid coupon discounts', coupon_paid_discounts),
            ('Total redeemed coupon discounts', coupon_total_discounts),
            ('Approved reviews total', review_counts['approved']),
            ('Pending reviews total', review_counts['pending']),
            ('Overall approved rating', review_avg_rating),
        ]:
            summary.append([label,value])
        for sheet in wb:
            sheet.freeze_panes='A2'; sheet.auto_filter.ref=sheet.dimensions
            for cell in sheet[1]: cell.font=Font(bold=True)
            for row in sheet.iter_rows(min_row=2):
                for cell in row:
                    if isinstance(cell.value,str): cell.data_type='s'
            for col in sheet.columns:
                sheet.column_dimensions[col[0].column_letter].width=min(55,max(16,max(len(str(c.value or '')) for c in col)+2))
        buffer=BytesIO(); wb.save(buffer)
        response=HttpResponse(buffer.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition']='attachment; filename="pocket3d-analytics.xlsx"'
        return response
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="pocket3d-sales.csv"'
        response.write('\ufeff')
        writer=csv.writer(response)
        writer.writerow(export_headers)
        for row in orders.order_by('pk').values_list(*export_fields).iterator(chunk_size=500):
            writer.writerow([*row[:-1], row[-1] or ''])
        return response
    return render(request,'dashboard/analytics/page.html',context)
