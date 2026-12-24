from decimal import Decimal
import django.db.models.deletion
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("business_hub", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="RetailPartner",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=160)),
                ("contact_name", models.CharField(blank=True, max_length=120)),
                ("phone", models.CharField(blank=True, max_length=30)),
                ("address", models.TextField(blank=True, max_length=500)),
                ("kind", models.CharField(choices=[("shop", "Shop"), ("special", "Special / known customer")], default="shop", max_length=10)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"db_table": "business_retail_partners", "ordering": ("name", "pk"), "default_permissions": ("view", "add", "change")},
        ),
        migrations.CreateModel(
            name="PartnerRate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("minimum_quantity", models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100000)])),
                ("unit_price", models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("99999999.99"))])),
                ("partner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="rates", to="business_hub.retailpartner")),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="partner_rates", to="business_hub.costprofile")),
            ],
            options={
                "db_table": "business_partner_rates", "ordering": ("profile_id", "minimum_quantity"),
                "default_permissions": ("view", "add", "change", "delete"),
                "constraints": [models.UniqueConstraint(fields=("partner", "profile", "minimum_quantity"), name="business_rate_unique_tier")],
            },
        ),
        migrations.CreateModel(
            name="WholesaleSupply",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("status", models.CharField(choices=[("quote", "Quotation"), ("supplied", "Supplied")], db_index=True, default="quote", max_length=10)),
                ("request_token", models.UUIDField(editable=False, unique=True)),
                ("partner_name", models.CharField(max_length=160)),
                ("partner_contact", models.CharField(blank=True, max_length=120)),
                ("partner_phone", models.CharField(blank=True, max_length=30)),
                ("partner_address", models.TextField(blank=True, max_length=500)),
                ("supply_date", models.DateField(blank=True, null=True)),
                ("delivery_expense", models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=10)),
                ("total_revenue", models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=28)),
                ("total_cost", models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=28)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("partner", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplies", to="business_hub.retailpartner")),
            ],
            options={
                "db_table": "business_wholesale_supplies", "ordering": ("-created_at", "-pk"),
                "default_permissions": ("view", "add", "change"),
                "indexes": [models.Index(fields=["partner", "status"], name="business_supply_partner_status")],
            },
        ),
        migrations.CreateModel(
            name="SupplyLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("item_name", models.CharField(max_length=300)),
                ("sku", models.CharField(max_length=60)),
                ("quantity", models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100000)])),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("line_revenue", models.DecimalField(decimal_places=2, max_digits=28)),
                ("line_cost", models.DecimalField(decimal_places=2, max_digits=28)),
                ("cost_revision", models.PositiveIntegerField()),
                ("cost_snapshot", models.JSONField()),
                ("profile", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="business_hub.costprofile")),
                ("supply", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="business_hub.wholesalesupply")),
            ],
            options={"db_table": "business_wholesale_lines", "ordering": ("pk",), "default_permissions": ()},
        ),
        migrations.CreateModel(
            name="SupplyPayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=28, validators=[MinValueValidator(Decimal("0.01"))])),
                ("paid_on", models.DateField()),
                ("method", models.CharField(choices=[("cash", "Cash"), ("upi", "UPI"), ("bank", "Bank transfer"), ("other", "Other")], max_length=20)),
                ("reference", models.CharField(blank=True, max_length=120)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("request_token", models.UUIDField(editable=False, unique=True)),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("supply", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="business_hub.wholesalesupply")),
            ],
            options={"db_table": "business_supply_payments", "ordering": ("-paid_on", "-pk"), "default_permissions": ("view", "add")},
        ),
    ]
