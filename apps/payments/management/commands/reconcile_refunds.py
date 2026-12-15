from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.orders.models import Order
from apps.payments.gateways.config import active_gateway_mode, gateway_runtime_allowed
from apps.payments.refunds import GatewayError, execute


class Command(BaseCommand):
    help = "Check approved refunds without creating new refunds."

    def add_arguments(self, parser):
        parser.add_argument("--actor-id", type=int, required=True)
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        mode = active_gateway_mode("cashfree", default="test")
        if not gateway_runtime_allowed("cashfree", mode) or not 1 <= options["limit"] <= 1000:
            raise CommandError("Gateway runtime disabled or limit outside 1–1000.")
        actor = (
            get_user_model()
            .objects.filter(pk=options["actor_id"], is_active=True, is_staff=True)
            .first()
        )
        if not actor or not actor.has_perm("orders.change_order"):
            raise CommandError("Authorized staff actor required.")
        ids = list(
            Order.objects.filter(
                payment_method="cashfree",
                payment_status="paid",
                studio_activity__action="refund_start",
            )
            .distinct()
            .order_by("pk")
            .values_list("pk", flat=True)[: options["limit"]]
        )
        failed = 0
        for pk in ids:
            try:
                state = execute(pk, actor, start=False)
                self.stdout.write(f"Order {pk}: {state}")
            except (GatewayError, ValidationError):
                failed += 1
                self.stderr.write(f"Order {pk}: unresolved")
        self.stdout.write(f"Checked {len(ids)}; errors {failed}")
        if failed:
            raise CommandError("Some refunds need review.")
