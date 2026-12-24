from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("catalog", "0005_category_seo_description_category_seo_title_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CostProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("product", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="business_cost_profile", to="catalog.product")),
                ("variant", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="business_cost_profile", to="catalog.productvariant")),
                ('material_grams', models.DecimalField('Filament used per good unit (g)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('material_rate_kg', models.DecimalField('Filament price (₹/kg)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('print_minutes', models.DecimalField('Print time per good unit (minutes)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('power_watts', models.DecimalField('Average printer power (watts)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('electricity_rate_kwh', models.DecimalField('Electricity rate (₹/kWh)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('machine_rate_hour', models.DecimalField('Machine wear / maintenance (₹/hour)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('labor_minutes', models.DecimalField('Labour per good unit (minutes)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('labor_rate_hour', models.DecimalField('Labour rate (₹/hour)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('finishing_per_unit', models.DecimalField('Finishing and consumables (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('packaging_per_unit', models.DecimalField('Packaging (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('overhead_per_unit', models.DecimalField('Allocated overhead (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('other_per_unit', models.DecimalField('Other expenses (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('failure_pct', models.DecimalField('Expected failed prints (%)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("95.00"))])),
                ('setup_per_batch', models.DecimalField('Setup cost (₹/batch)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))])),
                ('target_margin_pct', models.DecimalField('Target profit margin (%)', max_digits=10, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("95.00"))])),
                ("batch_capacity", models.PositiveIntegerField("Good units per production batch", default=1, validators=[MinValueValidator(1), MaxValueValidator(100000)])),
                ("revision", models.PositiveIntegerField(default=1, editable=False)),
                ("notes", models.TextField(blank=True, max_length=1000)),
            ],
            options={
                "db_table": "business_cost_profiles",
                "default_permissions": ("view", "add", "change"),
                "constraints": [
                    models.CheckConstraint(condition=(models.Q(product__isnull=False, variant__isnull=True) | models.Q(product__isnull=True, variant__isnull=False)), name="business_cost_exactly_one_scope"),
                ],
            },
        ),
        migrations.CreateModel(
            name="CostRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("revision", models.PositiveIntegerField()),
                ("snapshot", models.JSONField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="revisions", to="business_hub.costprofile")),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "business_cost_revisions",
                "ordering": ("-revision",),
                "default_permissions": (),
                "constraints": [
                    models.UniqueConstraint(fields=("profile", "revision"), name="business_cost_revision_unique"),
                ],
            },
        ),
    ]
