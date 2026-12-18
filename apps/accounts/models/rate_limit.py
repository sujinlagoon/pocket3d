from django.db import models


class LoginRateLimitBucket(models.Model):
    """Short-lived hashed login attempt counters shared by all app workers."""

    key = models.CharField(max_length=64, primary_key=True, serialize=False)
    attempts = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "account_login_rate_limits"
        default_permissions = ()
