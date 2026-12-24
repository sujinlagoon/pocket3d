from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("business_hub", "0002_wholesale_hub"),
        ("catalog", "0005_category_seo_description_category_seo_title_and_more"),
    ]
    operations = [
        migrations.AddField(
            model_name="wholesalesupply",
            name="tracking_only",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="supplyline",
            name="product",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="shop_supply_lines", to="catalog.product"),
        ),
        migrations.AddField(
            model_name="supplyline",
            name="variant",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="shop_supply_lines", to="catalog.productvariant"),
        ),
        migrations.AddField(
            model_name="supplypayment",
            name="receipt_group",
            field=models.UUIDField(blank=True, null=True, db_index=True, editable=False),
        ),
    ]
