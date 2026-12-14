from django.db import migrations

def seed(apps,schema_editor):
    Method = apps.get_model('payments','PaymentMethod')
    for code,position in [('cashfree',10),('razorpay',20),('cod',30)]:
        Method.objects.using(schema_editor.connection.alias).get_or_create(code=code,defaults={'sort_order':position})

class Migration(migrations.Migration):
    dependencies = [('payments','0001_initial')]
    operations = [migrations.RunPython(seed,migrations.RunPython.noop)]