from django.core.management.base import BaseCommand, CommandError
from apps.payments.gateways.cashfree_client import probe_credentials, CashfreeError

class Command(BaseCommand):
    help = 'Check Cashfree sandbox authentication without creating an order.'
    def handle(self, *args, **kwargs):
        try:
            if not probe_credentials():
                raise CashfreeError('Authentication not confirmed.')
        except CashfreeError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(self.style.SUCCESS('Cashfree sandbox authentication confirmed.'))
