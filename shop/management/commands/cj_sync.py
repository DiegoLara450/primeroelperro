"""Sync stock and tracking with CJ Dropshipping."""

from django.core.management.base import BaseCommand, CommandError

from shop import cj


class Command(BaseCommand):
    help = 'Sync CJ variants/stock and supplier tracking numbers.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--orders', action='store_true', help='Poll CJ for tracking numbers.'
        )
        parser.add_argument(
            '--products', action='store_true', help='Refresh variants and stock.'
        )
        parser.add_argument(
            '--all', action='store_true', help='Run both syncs (default).'
        )
        parser.add_argument('--limit', type=int, default=100)
        parser.add_argument(
            '--product-id', type=int, help='Sync only one product.'
        )

    def handle(self, *args, **options):
        if not cj.is_enabled():
            raise CommandError(
                'CJ is not configured. Set CJ_API_KEY (or CJ_ACCESS_TOKEN) in .env.'
            )

        everything = options['all'] or not (options['orders'] or options['products'])
        if options['product_id'] and not (everything or options['products']):
            raise CommandError('--product-id needs --products or --all.')

        if everything or options['products']:
            from shop.models import Product

            products = None
            if options['product_id']:
                products = Product.objects.filter(pk=options['product_id'])
                if not products.exists():
                    raise CommandError(f'No product with id {options["product_id"]}.')
            updated, disabled, errors = cj.sync_products(products)
            self.stdout.write(
                self.style.SUCCESS(
                    f'Stock: {updated} products updated, {disabled} disabled.'
                )
            )
            for error in errors:
                self.stderr.write(f'  {error}')

        if everything or options['orders']:
            checked, changed, errors = cj.sync_tracking(limit=options['limit'])
            self.stdout.write(
                self.style.SUCCESS(
                    f'Tracking: {checked} orders checked, {changed} updated.'
                )
            )
            for error in errors:
                self.stderr.write(f'  {error}')
