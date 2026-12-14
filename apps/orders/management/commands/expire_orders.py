from django.core.management.base import BaseCommand
from apps.orders.selectors import get_expired_order_ids
from apps.orders.services import expire_order
class Command(BaseCommand):
    help = 'Expire unpaid orders and restore reserved inventory.'
    def handle(self,*args,**options):
        count = sum(expire_order(order_id=pk) for pk in list(get_expired_order_ids()))
        self.stdout.write(self.style.SUCCESS(f'Expired orders: {count}'))
