"""Import products from a supplier CSV.

Rows are matched by supplier SKU (or by slug when there is no SKU), so
re-running the command updates existing products instead of duplicating them.
All prices are in USD.

Usage:
    python manage.py import_products products.csv --dry-run
    python manage.py import_products products.csv
"""

import csv
import mimetypes
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from shop.models import Category, Product

try:
    from PIL import Image
except ImportError:  # ImageField already needs Pillow, but stay tolerant
    Image = None

MAX_IMAGE_BYTES = 10 * 1024 * 1024
TIMEOUT = 15

# Spanish and English column names are both accepted.
ALIASES = {
    'name': ('name', 'nombre', 'producto', 'title', 'titulo'),
    'slug': ('slug', 'url'),
    'category': ('category', 'categoria', 'category_slug', 'slug_categoria'),
    'price': (
        'price', 'precio', 'precio_venta', 'precio_de_venta', 'sale_price'
    ),
    'description': ('description', 'descripcion', 'desc'),
    'name_es': ('name_es', 'nombre_es', 'spanish_name'),
    'description_es': ('description_es', 'descripcion_es', 'spanish_description'),
    'sale_price': (
        'sale_price', 'precio_rebaja', 'precio_de_rebaja', 'rebaja'
    ),
    'image_url': (
        'image_url', 'imagen_url', 'url_imagen', 'image', 'imagen',
        'foto', 'picture', 'image_link',
    ),
    'sku': (
        'sku', 'supplier_sku', 'sku_proveedor', 'codigo',
        'codigo_proveedor', 'seller_sku',
    ),
    'supplier': ('supplier', 'proveedor'),
    'cost': (
        'cost', 'costo', 'precio_costo', 'precio_de_costo',
        'wholesale_price', 'buy_price',
    ),
    'available': ('available', 'disponible', 'activo', 'status'),
    'shipping_estimate': (
        'shipping_estimate', 'envio_estimado', 'shipping', 'flete',
    ),
}

TRUE_VALUES = {'1', 'true', 't', 'yes', 'y', 'si', 'sí', 'activo', 'disponible'}
FALSE_VALUES = {'0', 'false', 'f', 'no', 'n', 'inactivo', 'no_disponible'}


def normalize_header(value):
    value = unicodedata.normalize('NFKD', (value or '').strip().lower())
    value = ''.join(char for char in value if not unicodedata.combining(char))
    return re.sub(r'[^a-z0-9]+', '_', value).strip('_')


def cell(row, headers, field):
    for alias in ALIASES[field]:
        column = headers.get(alias)
        if column is not None:
            return (row.get(column) or '').strip()
    return ''


def has_column(headers, field):
    return any(alias in headers for alias in ALIASES[field])


def parse_decimal(raw):
    """Convert '$1,234.50', '1.234,50' or '800.00' to Decimal."""
    text = re.sub(r'[^0-9.,-]', '', (raw or '').strip())
    if not text or text in {'-', '.', ','}:
        return None

    negative = text.startswith('-')
    text = text.lstrip('-')

    if ',' in text and '.' in text:
        decimal_sep = ',' if text.rfind(',') > text.rfind('.') else '.'
        thousands_sep = '.' if decimal_sep == ',' else ','
        text = text.replace(thousands_sep, '').replace(decimal_sep, '.')
    elif ',' in text or '.' in text:
        sep = ',' if ',' in text else '.'
        parts = text.split(sep)
        if len(parts) > 2:
            text = text.replace(sep, '')
        elif len(parts[-1]) == 3 and len(parts[0]) <= 3:
            # "1,200" or "1.200" are treated as thousands.
            text = text.replace(sep, '')
        else:
            text = text.replace(sep, '.')

    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return -value if negative else value


def parse_bool(raw):
    value = normalize_header(raw)
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    return None


def unique_slug(model, base, instance=None):
    queryset = model.objects.all()
    if instance and instance.pk:
        queryset = queryset.exclude(pk=instance.pk)

    base = (slugify(base) or 'product')[:180]
    candidate = base
    counter = 2
    while queryset.filter(slug=candidate).exists():
        suffix = f'-{counter}'
        candidate = f'{base[:200 - len(suffix)]}{suffix}'
        counter += 1
    return candidate


def download_image(url, slug, sku):
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValueError('URL must be http or https')

    request = Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Primero el Perro - importador CSV)',
        'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
    })
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            content_type = response.headers.get('Content-Type', '').split(';')[0].strip().lower()
            data = response.read(MAX_IMAGE_BYTES + 1)
    except (URLError, OSError) as exc:
        raise ValueError(f'could not download ({exc})') from exc

    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError('image is larger than 10 MB')
    if not content_type.startswith('image/'):
        raise ValueError(f'URL did not return an image ({content_type or "unknown"})')

    extension = mimetypes.guess_extension(content_type) or Path(parsed.path).suffix.lower()
    if extension in ('.jpe', '.jfif', '.jpeg'):
        extension = '.jpg'
    if extension not in ('.jpg', '.png', '.webp', '.gif'):
        raise ValueError(f'unsupported format ({extension or content_type})')

    if Image is not None:
        try:
            Image.open(BytesIO(data)).verify()
        except Exception as exc:
            raise ValueError('image file is corrupt') from exc

    base = slugify(f'{slug}-{sku}')[:80] or 'product'
    return f'{base}{extension}', ContentFile(data)


class Command(BaseCommand):
    help = 'Import or update products from a supplier CSV (prices in USD).'

    def add_arguments(self, parser):
        parser.add_argument('csv_file', help='Path to the CSV file')
        parser.add_argument(
            '--supplier', default='',
            help='Default supplier when the CSV has no supplier column',
        )
        parser.add_argument(
            '--category', default='',
            help='Default category (created if missing). Default: Dropshipping',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Show what would happen without saving changes',
        )
        parser.add_argument(
            '--no-images', action='store_true',
            help="Don't download images from the CSV",
        )
        parser.add_argument(
            '--force-images', action='store_true',
            help='Re-download images even when the URL has not changed',
        )

    def handle(self, *args, **options):
        path = Path(options['csv_file']).expanduser()
        if not path.is_file():
            raise CommandError(f'File not found: {path}')

        created = updated = 0
        errors = []

        try:
            handle = path.open('r', encoding='utf-8-sig', newline='')
        except OSError as exc:
            raise CommandError(f'Could not read {path}: {exc}') from exc

        with handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise CommandError('The CSV is empty or has no headers')

            headers = {
                normalize_header(name): name
                for name in reader.fieldnames if name
            }
            for required in ('name', 'price'):
                if not has_column(headers, required):
                    raise CommandError(
                        f'Missing required column "{required}". '
                        f'Columns found: {", ".join(reader.fieldnames)}'
                    )

            for line, row in enumerate(reader, start=2):
                values = [value for value in row.values() if isinstance(value, str)]
                if not any(value.strip() for value in values):
                    continue
                try:
                    if self.process_row(row, headers, options, line):
                        created += 1
                    else:
                        updated += 1
                except Exception as exc:
                    errors.append(f'row {line}: {exc}')
                    self.stderr.write(self.style.ERROR(f'Row {line}: {exc}'))

        self.stdout.write(
            self.style.SUCCESS(
                f'Import finished: {created} created, '
                f'{updated} updated, {len(errors)} error(s).'
            )
        )
        if errors:
            raise CommandError(f'{len(errors)} row(s) could not be imported.')

    def process_row(self, row, headers, options, line):
        name = cell(row, headers, 'name')
        if not name:
            raise ValueError('missing product name')

        price = parse_decimal(cell(row, headers, 'price'))
        if price is None:
            raise ValueError(f'invalid price: {cell(row, headers, "price")!r}')
        if price < 0:
            raise ValueError('price cannot be negative')

        supplier = cell(row, headers, 'supplier') or options['supplier']
        sku = cell(row, headers, 'sku')
        slug_base = cell(row, headers, 'slug') or name
        slug = slugify(slug_base) or slugify(name) or f'product-{line}'

        category_name = (
            cell(row, headers, 'category') or options['category'] or 'Dropshipping'
        )
        description = cell(row, headers, 'description')
        name_es = cell(row, headers, 'name_es')
        description_es = cell(row, headers, 'description_es')
        image_url = cell(row, headers, 'image_url')

        cost_raw = cell(row, headers, 'cost')
        cost = parse_decimal(cost_raw) if cost_raw else None

        sale_raw = cell(row, headers, 'sale_price')
        sale_price = parse_decimal(sale_raw) if sale_raw else None

        available_raw = cell(row, headers, 'available')
        available = parse_bool(available_raw)

        shipping_raw = cell(row, headers, 'shipping_estimate')
        shipping_estimate = parse_decimal(shipping_raw) if shipping_raw else None

        existing = None
        if sku:
            queryset = Product.objects.all()
            if supplier:
                queryset = queryset.filter(supplier=supplier, supplier_sku=sku)
            else:
                queryset = queryset.filter(supplier_sku=sku)
            existing = queryset.first()
        if existing is None:
            existing = Product.objects.filter(slug=slug).first()

        is_new = existing is None
        action = 'Create' if is_new else 'Update'
        if options['dry_run']:
            self.stdout.write(
                f'[dry run] {action} "{name}" · ${price} · {category_name}'
            )
            return is_new

        # Only now create the category: --dry-run must not write to the DB.
        category = self.get_category(category_name)

        old_image_url = existing.supplier_image_url if existing else ''
        needs_image = bool(image_url) and (
            options['force_images']
            or image_url != old_image_url
            or (existing is not None and not existing.image)
        )
        image_file = None
        if needs_image and not options['no_images']:
            try:
                filename, image_file = download_image(image_url, slug, sku)
            except ValueError as exc:
                self.stderr.write(
                    self.style.WARNING(f'Row {line}: image skipped ({exc})')
                )

        with transaction.atomic():
            if existing:
                product = existing
                product.name = name
                if cell(row, headers, 'slug'):
                    product.slug = unique_slug(Product, slug, product)
                product.category = category
                product.price = price
                if available is not None:
                    product.available = available
            else:
                product = Product(
                    name=name,
                    slug=unique_slug(Product, slug),
                    category=category,
                    price=price,
                    available=available if available is not None else True,
                )

            if has_column(headers, 'description'):
                product.description = description
            if has_column(headers, 'name_es'):
                product.name_es = name_es
            if has_column(headers, 'description_es'):
                product.description_es = description_es
            if has_column(headers, 'cost'):
                product.cost = cost
            if has_column(headers, 'shipping_estimate') and shipping_estimate is not None:
                product.shipping_estimate = shipping_estimate
            if has_column(headers, 'sale_price'):
                product.sale_price = sale_price
            if supplier:
                product.supplier = supplier
            if sku:
                product.supplier_sku = sku
            if image_url:
                product.supplier_image_url = image_url

            if image_file is not None:
                product.image.save(filename, image_file, save=False)

            product.save()

        self.stdout.write(
            f'{self.style.SUCCESS(action)}: "{name}" (id={product.pk})'
        )
        return is_new

    def get_category(self, raw_name):
        raw_name = raw_name.strip()[:200]
        category = (
            Category.objects.filter(slug=slugify(raw_name)).first()
            or Category.objects.filter(name__iexact=raw_name).first()
        )
        if category:
            return category
        return Category.objects.create(
            name=raw_name,
            slug=unique_slug(Category, slugify(raw_name) or 'categoria'),
        )
