"""Create the store categories, demo coupons and loyalty account.

Idempotent: safe to run again after a redeploy. The categories use the public
Spanish slugs expected by the URLs (/perros/, /gatos/, /destacados/) while
the CSV importer keeps matching the English names from CJ.
"""

from decimal import Decimal

from django.core.management.base import BaseCommand

from shop.models import Category, Coupon, LoyaltyAccount


# CSV category name -> (Spanish label, public slug).
DEMO_CATEGORIES = (
    ('Dogs', ('Perros', 'perros')),
    ('Cats', ('Gatos', 'gatos')),
    ('Featured', ('Destacados', 'destacados')),
)

DEMO_COUPONS = (
    {
        'code': 'BIENVENIDO',
        'description': '10% de descuento en tu primera compra',
        'percent': Decimal('10.00'),
        'min_subtotal': Decimal('0.00'),
    },
    {
        'code': 'MASCOTA20',
        'description': '20% de descuento desde $100 USD',
        'percent': Decimal('20.00'),
        'min_subtotal': Decimal('100.00'),
    },
    {
        'code': 'REGALO5',
        'description': '$5 USD de descuento desde $50 USD',
        'amount_usd': Decimal('5.00'),
        'min_subtotal': Decimal('50.00'),
    },
)


class Command(BaseCommand):
    help = 'Seed categories, demo coupons and the demo loyalty account.'

    def handle(self, *args, **options):
        for name, (name_es, slug) in DEMO_CATEGORIES:
            category = (
                Category.objects.filter(name__iexact=name).first()
                or Category.objects.filter(slug=slug).first()
            )
            if category is None:
                Category.objects.create(name=name, name_es=name_es, slug=slug)
                action = 'Created'
            else:
                category.name_es = name_es
                category.slug = slug
                category.save(update_fields=['name_es', 'slug'])
                action = 'Ready'
            self.stdout.write(f'{action}: {name} -> /{slug}/')

        for values in DEMO_COUPONS:
            coupon, created = Coupon.objects.get_or_create(
                code=values['code'],
                defaults=values,
            )
            action = 'Created' if created else 'Already present'
            self.stdout.write(f'{action}: {coupon.code}')

        account, created = LoyaltyAccount.objects.get_or_create(
            email='demo@primeroelperro.test',
            defaults={'points': 200, 'lifetime_points': 200},
        )
        action = 'Created' if created else 'Already present'
        self.stdout.write(f'{action}: {account.email} ({account.points} puntos)')

        self.stdout.write(self.style.SUCCESS('Demo store data ready.'))
