from django.apps import AppConfig


class CmsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.cms"
    verbose_name = "CMS, Settings and Legal"

    def ready(self):
        from . import signals  # noqa: F401
