from django.core.validators import RegexValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("cms", "0004_businesssettings_footer_logo_and_more")]

    operations = [
        migrations.AddField(
            model_name="businesssettings", name="whatsapp_number",
            field=models.CharField(
                max_length=16, blank=True, default="",
                validators=[RegexValidator(r"^\+[1-9][0-9]{6,14}$", "Use an international number with country code.")],
            ),
        ),
        migrations.AddField(
            model_name="businesssettings", name="business_hours",
            field=models.CharField(max_length=160, blank=True, default=""),
        ),
        migrations.AddField(
            model_name="businesssettings", name="grievance_name",
            field=models.CharField(max_length=120, blank=True, default=""),
        ),
        migrations.AddField(
            model_name="businesssettings", name="grievance_designation",
            field=models.CharField(max_length=120, blank=True, default=""),
        ),
        migrations.AddField(
            model_name="businesssettings", name="grievance_email",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="businesssettings", name="grievance_phone",
            field=models.CharField(max_length=30, blank=True, default=""),
        ),
    ]
