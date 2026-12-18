from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_alter_user_options_accountauditlog"),
    ]

    operations = [
        migrations.CreateModel(
            name="LoginRateLimitBucket",
            fields=[
                ("key", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("expires_at", models.DateTimeField(db_index=True)),
            ],
            options={
                "db_table": "account_login_rate_limits",
                "default_permissions": (),
            },
        ),
    ]
