from django.db import migrations, models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies = [('orders','0003_orderactivity')]
    operations = [migrations.CreateModel(name='Shipment', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('created_at', models.DateTimeField(auto_now_add=True)),
        ('updated_at', models.DateTimeField(auto_now=True)),
        ('courier', models.CharField(max_length=100)),
        ('awb', models.CharField(max_length=100)),
        ('tracking_url', models.URLField(blank=True,max_length=500)),
        ('dispatched_at', models.DateTimeField()),
        ('order', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='shipment',to='orders.order')),
    ], options={'db_table':'order_shipments'})]
