import csv
from io import BytesIO
from apps.catalog.inventory import with_inventory
from datetime import timedelta, date, datetime, time
from decimal import Decimal
from django.db.models import Sum, Count, F, Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from apps.orders.studio_views import access
from apps.orders.models import Order, OrderItem
from apps.catalog.models import Product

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
    paid = orders.filter(payment_status='paid', status__in=['confirmed','processing','shipped','delivered'])
    items = OrderItem.objects.filter(order__in=paid)
    zero = Decimal('0.00')
    revenue = paid.aggregate(v=Sum('total'))['v'] or zero
    merchandise = paid.aggregate(v=Sum('merchandise_total'))['v'] or zero
    refunds = orders.filter(payment_status='refunded').aggregate(v=Sum('total'))['v'] or zero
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
    due = orders.filter(payment_method='cod',payment_status='pending',status__in=['confirmed','processing','shipped','delivered']).aggregate(v=Sum('total'))['v'] or zero
    context = dict(start=start,end=end,revenue=revenue,merchandise=merchandise,refunds=refunds,due=due,order_count=orders.count(),paid_count=paid.count(),cancelled=orders.filter(status='cancelled').count(),customers=paid.values('user_id').distinct().count(),methods=methods,best=best,categories=categories,daily=daily,cost=cost,missing=missing,profit=None if missing else merchandise-cost)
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
    if request.GET.get('export') == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook(); ws = wb.active; ws.title = 'Orders'
        ws.append(['Order reference','Created date','Method','Status','Payment status','Total INR'])
        for row in orders.order_by('pk').values_list('order_number','created_at','payment_method','status','payment_status','total').iterator(chunk_size=500):
            ws.append([row[0],timezone.localtime(row[1]).isoformat(),*row[2:]])
        inv = wb.create_sheet('Current inventory'); inv.append(['Product','SKU','Quantity','Status'])
        for row in inventory:
            inv.append([row['name'],row['sku'],row['quantity'],row['state']])
        summary = wb.create_sheet('Summary'); summary.append(['Metric','Value'])
        for label,value in [('Paid order value',revenue),('Refunded order value',refunds),('COD outstanding',due),('Known estimated cost',cost),('Missing cost units',missing),('Estimated merchandise margin',context['profit'])]:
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
        writer.writerow(['Order reference','Created date','Method','Status','Payment status','Total INR'])
        for row in orders.order_by('pk').values_list('order_number','created_at','payment_method','status','payment_status','total').iterator(chunk_size=500):
            writer.writerow(row)
        return response
    return render(request,'dashboard/analytics/page.html',context)
