from django.core.management.base import BaseCommand
from django.db.models import F, Q
from django.utils import timezone

from apps.notifications.constants import DeliveryStatus
from apps.notifications.models import EmailNotification
from apps.notifications.services import deliver_email_notification


class Command(BaseCommand):
    help = "Process pending and retrying transactional email notifications in the outbox."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        limit = max(1, min(500, options["limit"]))
        now = timezone.now()
        due_ids = list(
            EmailNotification.objects.filter(
                status__in=[DeliveryStatus.PENDING, DeliveryStatus.RETRYING],
                is_retryable=True,
                attempt_count__lt=F("max_attempts"),
            )
            .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=now))
            .order_by("created_at", "pk")
            .values_list("pk", flat=True)[:limit]
        )
        sent = 0
        deferred = 0
        for nid in due_ids:
            notif = deliver_email_notification(nid)
            if notif and notif.status == DeliveryStatus.SENT:
                sent += 1
            else:
                deferred += 1
        self.stdout.write(self.style.SUCCESS(f"Processed {len(due_ids)} emails (sent={sent}, deferred={deferred})"))
