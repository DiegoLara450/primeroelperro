"""Small, dependency-free SEO endpoints: robots.txt and sitemap.xml."""

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render

from .models import Category, Product
from .templatetags.currency import converted_amount

STATIC_PAGES = (
    ('/', '1.0'),
    ('/perros/', '0.8'),
    ('/gatos/', '0.8'),
    ('/destacados/', '0.8'),
    ('/rebajas/', '0.8'),
)


def _absolute(path):
    if not path.startswith('/'):
        path = '/' + path
    return f'{settings.SITE_URL.rstrip("/")}{path}'


def product_schema(product, request):
    """schema.org Product data for rich results, in the visitor's currency."""
    currency = request.session.get('currency', 'USD')
    images = []
    if product.photo_url:
        images.append(request.build_absolute_uri(product.photo_url))
    for image in product.images.all()[:4]:
        images.append(request.build_absolute_uri(image.image.url))

    return {
        '@context': 'https://schema.org',
        '@type': 'Product',
        'name': product.local_name,
        'description': product.local_description,
        'image': images,
        'sku': product.supplier_sku or str(product.pk),
        'brand': {'@type': 'Brand', 'name': 'Primero el Perro'},
        'offers': {
            '@type': 'Offer',
            'url': request.build_absolute_uri(product.get_absolute_url()),
            'priceCurrency': currency,
            'price': str(converted_amount(product.effective_price, currency)),
            'availability': (
                'https://schema.org/InStock'
                if product.available else 'https://schema.org/OutOfStock'
            ),
            'itemCondition': 'https://schema.org/NewCondition',
        },
    }


def robots_txt(request):
    lines = [
        'User-agent: *',
        'Allow: /',
        'Disallow: /admin/',
        'Disallow: /carrito/',
        'Disallow: /checkout/',
        'Disallow: /pago/',
        'Disallow: /pedido/',
        'Disallow: /stripe/',
        '',
        f'Sitemap: {_absolute("/sitemap.xml")}',
    ]
    return HttpResponse('\n'.join(lines), content_type='text/plain; charset=utf-8')


def sitemap_xml(request):
    entries = []

    for path, priority in STATIC_PAGES:
        entries.append({
            'loc': _absolute(path),
            'lastmod': '',
            'priority': priority,
        })

    for category in Category.objects.all():
        entries.append({
            'loc': _absolute(category.get_absolute_url()),
            'lastmod': '',
            'priority': '0.7',
        })

    products = Product.objects.filter(available=True).select_related('category')
    for product in products:
        entries.append({
            'loc': _absolute(product.get_absolute_url()),
            'lastmod': product.updated.date().isoformat(),
            'priority': '0.6',
        })

    # Static sections and category slugs can overlap; keep one URL each.
    seen = set()
    unique_entries = []
    for entry in entries:
        if entry['loc'] in seen:
            continue
        seen.add(entry['loc'])
        unique_entries.append(entry)

    return render(
        request,
        'shop/seo/sitemap.xml',
        {'urls': unique_entries},
        content_type='application/xml',
    )
