from django.db import migrations, models
import django.db.models.deletion
from uuid import uuid5, NAMESPACE_URL

def backfill(apps, schema_editor):
    Order = apps.get_model('orders','Order')
    Ledger = apps.get_model('payments','RefundLedger')
    Attempt = apps.get_model('payments','PaymentAttempt')
    Activity = apps.get_model('orders','OrderActivity')
    db = schema_editor.connection.alias
    for order in Order.objects.using(db).filter(payment_method='cashfree',studio_activity__action='refund_start').distinct().iterator():
        attempts = list(Attempt.objects.using(db).filter(order_id=order.pk,gateway='cashfree',status='paid')[:2])
        if len(attempts)!=1 or attempts[0].amount!=order.total or attempts[0].currency!=order.currency:
            raise RuntimeError('Refund history requires review: order '+str(order.pk))
        event=Activity.objects.using(db).filter(order_id=order.pk,action='refund_status').order_by('-created_at','-pk').first()
        state='SUCCESS' if order.payment_status=='refunded' else (event.after if event else 'INITIATED')
        Ledger.objects.using(db).create(order_id=order.pk,reference='rf_'+uuid5(NAMESPACE_URL,'pocket3d-refund:'+str(order.idempotency_key)).hex,provider_order_id=attempts[0].provider_order_id,amount=order.total,state=state)

class Migration(migrations.Migration):
    dependencies=[('payments','0005_checkoutcartsnapshot_gatewayobservation')]
    operations=[migrations.CreateModel(name='RefundLedger',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('created_at',models.DateTimeField(auto_now_add=True)),('updated_at',models.DateTimeField(auto_now=True)),('reference',models.CharField(max_length=35,unique=True)),('provider_order_id',models.CharField(max_length=128)),('amount',models.DecimalField(max_digits=18,decimal_places=2)),('state',models.CharField(default='INITIATED',max_length=20)),('order',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='refund_ledger',to='orders.order'))],options={'db_table':'payment_refund_ledger'}),migrations.RunPython(backfill,migrations.RunPython.noop)]
