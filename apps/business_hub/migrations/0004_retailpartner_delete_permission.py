from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("business_hub", "0003_shop_tracker")]
    operations = [
        migrations.AlterModelOptions(
            name="retailpartner",
            options={"ordering": ("name", "pk"), "default_permissions": ("view", "add", "change", "delete")},
        ),
    ]
