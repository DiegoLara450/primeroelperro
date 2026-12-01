"""Context shared by every template: cart count, region and preferences."""

from django.conf import settings

from .cart import item_count
from .region import country_display, is_latam


def cart_counter(request):
    """Expose the session values chosen by RegionMiddleware."""
    code = request.session.get('visitor_country_code')
    language = request.session.get('django_language', 'en')
    if language not in {'en', 'es'}:
        language = 'en'

    return {
        'cart_count': item_count(request),
        'visitor_country_code': code,
        'visitor_country': country_display(code, language),
        'currency': request.session.get(
            'currency', 'MXN' if is_latam(code) else 'USD'
        ),
        'language': language,
        'is_latam': is_latam(code),
        'stripe_enabled': bool(
            settings.STRIPE_PUBLISHABLE_KEY and settings.STRIPE_SECRET_KEY
        ),
        'stripe_publishable_key': settings.STRIPE_PUBLISHABLE_KEY,
        'site_url': settings.SITE_URL.rstrip('/'),
    }
