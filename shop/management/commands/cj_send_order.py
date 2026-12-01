"""Send one customer order to CJ Dropshipping."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from shop import cj
from shop.models import Order


class Command(BaseCommand):
    help = 'Create the CJ purchase order for an existing store order.'

    def add_arguments(self, parser):
        parser.add_argument('order_id', type=int)
        parser.add_argument(
            '--sandbox', action='store_true',
            help='Create it as a CJ sandbox order for this run.',
        )

    def handle(self, *args, **options):
        if not cj.is_enabled():
            raise CommandError('CJ is not configured; check CJ_API_KEY in .env.')
        try:
            order = Order.objects.get(pk=options['order_id'])
        except Order.DoesNotExist:
            raise CommandError(f'No order with id {options["order_id"]}.')

        previous = settings.CJ_SANDBOX
        if options['sandbox']:
            settings.CJ_SANDBOX = True
        try:
            record = cj.create_order(order)
        finally:
            settings.CJ_SANDBOX = previous

        self.stdout.write(
            self.style.SUCCESS(
                f'Order #{order.pk} sent to CJ: {record.cj_order_id} '
                f'(store order number {record.order_number}).'
            )
        )
