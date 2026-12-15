from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from apps.payments.cashfree_lifecycle import apply_state
from apps.payments.gateways.cashfree_checkout import GatewayError, call
from apps.payments.gateways.config import active_gateway_mode, gateway_runtime_allowed
from apps.payments.models import PaymentAttempt


class Command(BaseCommand):
    help = "Verify pending and historical payment attempts against Cashfree."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        mode = active_gateway_mode("cashfree", default="test")
        if not gateway_runtime_allowed("cashfree", mode):
            raise CommandError("Cashfree runtime is disabled for the current environment.")
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Limit must be 1–1000.")
        attempts = (
            PaymentAttempt.objects.filter(gateway="cashfree")
            .filter(
                Q(order__status="pending_payment")
                | (Q(order__payment_status="paid") & ~Q(status="paid"))
            )
            .order_by("updated_at", "pk")[:limit]
        )
        checked = errors = 0
        for attempt in attempts:
            pid = attempt.provider_order_id
            if (
                len(pid) != 36
                or not pid.startswith("p3d_")
                or any(c not in "0123456789abcdef" for c in pid[4:])
            ):
                errors += 1
                self.stderr.write(f"Attempt {attempt.pk}: invalid provider reference")
                continue
            try:
                order = apply_state(attempt.pk, call("/" + pid, mode=mode))
                checked += 1
                self.stdout.write(f"Attempt {attempt.pk}: {order.payment_status} / {order.status}")
            except GatewayError:
                errors += 1
                self.stderr.write(f"Attempt {attempt.pk}: verification unavailable; inventory retained")
        self.stdout.write(f"Checked: {checked}; unresolved: {errors}")
        if errors:
            raise CommandError("Some attempts require review.")
