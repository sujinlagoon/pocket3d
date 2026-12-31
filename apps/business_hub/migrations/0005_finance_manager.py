from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("business_hub", "0004_retailpartner_delete_permission"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="FinanceEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("funds", "Add money"), ("purchase", "Purchase"), ("expense", "Other expense"), ("gst", "Government GST payment")], max_length=12)),
                ("entry_date", models.DateField(db_index=True)),
                ("description", models.CharField(max_length=200)),
                ("category", models.CharField(blank=True, max_length=80)),
                ("method", models.CharField(choices=[("cash", "Cash"), ("upi", "UPI"), ("bank", "Bank transfer"), ("other", "Other")], max_length=12)),
                ("supplier", models.CharField(blank=True, max_length=160)),
                ("invoice_number", models.CharField(blank=True, max_length=100)),
                ("tax_period", models.CharField(blank=True, max_length=30)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("notes", models.TextField(blank=True)),
                ("base_amount", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("purchase_gst", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("delivery", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("total", models.DecimalField(decimal_places=2, max_digits=18)),
                ("request_token", models.UUIDField(editable=False, unique=True)),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("voided_at", models.DateTimeField(blank=True, null=True)),
                ("voided_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("void_reason", models.CharField(blank=True, max_length=200)),
                ("receipt", models.BinaryField(blank=True, editable=False, null=True)),
                ("receipt_name", models.CharField(blank=True, editable=False, max_length=120)),
                ("receipt_type", models.CharField(blank=True, editable=False, max_length=40)),
            ],
            options={
                "ordering": ("-entry_date", "-pk"),
                "indexes": [models.Index(fields=["kind", "entry_date"], name="finance_kind_date_idx")],
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("total__gt", 0)), name="finance_positive_total"),
                    models.CheckConstraint(condition=models.Q(("base_amount__gte", 0), ("delivery__gte", 0), ("purchase_gst__gte", 0)), name="finance_nonnegative_parts"),
                ],
            },
        ),
        migrations.CreateModel(
            name="FinancePurchaseLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lines", to="business_hub.financeentry")),
                ("product_name", models.CharField(max_length=160)),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=10)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=12)),
                ("gst_mode", models.CharField(choices=[("rate", "GST %"), ("amount", "GST amount")], max_length=8)),
                ("gst_rate", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                ("taxable_amount", models.DecimalField(decimal_places=2, max_digits=18)),
                ("gst_amount", models.DecimalField(decimal_places=2, max_digits=18)),
                ("total", models.DecimalField(decimal_places=2, max_digits=18)),
            ],
            options={
                "ordering": ("pk",), "default_permissions": (),
                "constraints": [models.CheckConstraint(condition=models.Q(("gst_amount__gte", 0), ("quantity__gt", 0), ("taxable_amount__gte", 0), ("total__gte", 0), ("unit_price__gte", 0)), name="finance_line_valid_amounts")],
            },
        ),
    ]
