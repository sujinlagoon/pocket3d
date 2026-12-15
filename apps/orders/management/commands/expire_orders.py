from django.core.management.base import BaseCommand, CommandError

from apps.orders.selectors import get_expired_order_ids
from apps.orders.services import expire_order


class Command(BaseCommand):
    help = "Expire unpaid orders without active payment sessions and restore reserved inventory & coupons."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Limit must be between 1 and 1000.")
        count = sum(1 for pk in list(get_expired_order_ids(limit=limit)) if expire_order(order_id=pk))
        self.stdout.write(self.style.SUCCESS(f"Expired orders: {count}"))
