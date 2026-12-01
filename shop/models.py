import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import get_language, gettext_lazy as _


class Category(models.Model):
    name = models.CharField(max_length=200, db_index=True)
    name_es = models.CharField(_('Spanish name'), max_length=200, blank=True)
    slug = models.SlugField(max_length=200, unique=True)

    class Meta:
        ordering = ('name',)
        verbose_name = _('category')
        verbose_name_plural = _('categories')

    def __str__(self):
        return self.name

    @property
    def local_name(self):
        """Spanish name for Latin American visitors, English otherwise."""
        if get_language() == 'es' and self.name_es:
            return self.name_es
        return self.name

    def get_absolute_url(self):
        return reverse(
            'shop:product_list_by_category',
            args=[self.slug]
        )


class Product(models.Model):
    category = models.ForeignKey(
        Category,
        related_name='products',
        on_delete=models.CASCADE
    )

    name = models.CharField(max_length=200, db_index=True)
    name_es = models.CharField(_('Spanish name'), max_length=200, blank=True)
    slug = models.SlugField(max_length=200, db_index=True)
    image = models.ImageField(
        upload_to='products/%Y/%m/%d',
        blank=True
    )
    description = models.TextField(blank=True)
    description_es = models.TextField(_('Spanish description'), blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    sale_price = models.DecimalField(
        _('sale price'),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )

    # Supplier data (dropshipping). All money values are stored in USD.
    supplier = models.CharField(
        _('supplier'), max_length=120, blank=True, db_index=True
    )
    supplier_sku = models.CharField(
        _('supplier SKU'), max_length=120, blank=True, db_index=True
    )
    supplier_image_url = models.URLField(
        _('supplier image URL'), max_length=500, blank=True
    )
    cost = models.DecimalField(
        _('cost (USD)'), max_digits=10, decimal_places=2, null=True, blank=True
    )
    shipping_estimate = models.DecimalField(
        _('estimated shipping (USD)'), max_digits=10, decimal_places=2, default=0,
        help_text=_('Estimated shipping from CJ, included in the final price.')
    )
    # Resolved from CJ when syncing, so orders always use a real variant.
    supplier_variant_sku = models.CharField(
        _('supplier variant SKU'), max_length=120, blank=True, db_index=True
    )
    supplier_vid = models.CharField(
        _('supplier variant ID'), max_length=120, blank=True
    )
    stock = models.PositiveIntegerField(_('supplier stock'), null=True, blank=True)
    stock_checked_at = models.DateTimeField(
        _('stock checked at'), null=True, blank=True
    )
    disabled_by_stock = models.BooleanField(default=False, editable=False)

    available = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('name',)
        indexes = [
            models.Index(fields=['id', 'slug']),
            models.Index(fields=['supplier', 'supplier_sku']),
        ]

    def __str__(self):
        return self.name

    @property
    def local_name(self):
        if get_language() == 'es' and self.name_es:
            return self.name_es
        return self.name

    @property
    def local_description(self):
        if get_language() == 'es' and self.description_es:
            return self.description_es
        return self.description

    def get_absolute_url(self):
        return reverse(
            'shop:product_detail',
            args=[self.id, self.slug]
        )

    @property
    def photo_url(self):
        """Local photo when present, otherwise the supplier's real photo.

        Production databases are seeded from CSV without downloading 70+ MB of
        images into an ephemeral host, so the supplier URL is the fallback.
        """
        if self.image:
            return self.image.url
        return self.supplier_image_url

    @property
    def on_sale(self):
        """Only counts as a sale when the sale price is actually lower."""
        return self.sale_price is not None and self.sale_price < self.price

    @property
    def effective_price(self):
        return self.sale_price if self.on_sale else self.price

    @property
    def discount_percent(self):
        if not self.on_sale or not self.price:
            return 0
        return int(round((1 - self.sale_price / self.price) * 100))


class ProductImage(models.Model):
    """Additional product photos taken from the supplier."""

    product = models.ForeignKey(
        Product,
        related_name='images',
        on_delete=models.CASCADE,
    )
    image = models.ImageField(_('image'), upload_to='products/%Y/%m/%d/gallery')
    source_url = models.URLField(_('source URL'), max_length=500, blank=True)
    position = models.PositiveIntegerField(_('position'), default=0)

    class Meta:
        ordering = ('position', 'id')
        verbose_name = _('product image')
        verbose_name_plural = _('product images')

    def __str__(self):
        return f'{self.product.name} — image {self.position + 1}'


class Coupon(models.Model):
    """A reusable discount code. All amounts are stored in USD."""

    code = models.CharField(_('code'), max_length=40, unique=True)
    description = models.CharField(_('description'), max_length=200, blank=True)
    percent = models.DecimalField(
        _('percent discount'), max_digits=5, decimal_places=2,
        null=True, blank=True,
        help_text=_('Use either a percentage or a fixed USD amount, not both.'),
    )
    amount_usd = models.DecimalField(
        _('fixed discount (USD)'), max_digits=10, decimal_places=2,
        null=True, blank=True,
    )
    min_subtotal = models.DecimalField(
        _('minimum subtotal (USD)'), max_digits=10, decimal_places=2, default=0,
    )
    max_uses = models.PositiveIntegerField(
        _('maximum uses'), default=0,
        help_text=_('0 means unlimited.'),
    )
    uses = models.PositiveIntegerField(_('uses'), default=0, editable=False)
    active = models.BooleanField(_('active'), default=True)
    valid_until = models.DateTimeField(_('valid until'), null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created',)
        verbose_name = _('coupon')
        verbose_name_plural = _('coupons')

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip().upper()
        super().save(*args, **kwargs)

    def is_valid(self, subtotal):
        """Return (is_valid, translated_reason)."""
        subtotal = Decimal(str(subtotal or 0))
        if not self.active:
            return False, _('This coupon is not active.')
        if self.valid_until and self.valid_until < timezone.now():
            return False, _('This coupon has expired.')
        if self.max_uses and self.uses >= self.max_uses:
            return False, _('This coupon has reached its usage limit.')
        if subtotal < self.min_subtotal:
            return False, _('This coupon requires a minimum purchase of %s.') % (
                f'${self.min_subtotal:,.2f} USD'
            )
        return True, ''

    def discount_for(self, subtotal):
        subtotal = Decimal(str(subtotal or 0))
        if self.percent:
            value = subtotal * self.percent / Decimal('100')
        elif self.amount_usd:
            value = Decimal(str(self.amount_usd))
        else:
            value = Decimal('0')
        value = min(subtotal, value)
        return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class LoyaltyAccount(models.Model):
    """Points for a customer, identified by the email used at checkout."""

    email = models.EmailField(_('email'), unique=True)
    points = models.PositiveIntegerField(_('points'), default=0)
    lifetime_points = models.PositiveIntegerField(_('lifetime points'), default=0)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created',)
        verbose_name = _('loyalty account')
        verbose_name_plural = _('loyalty accounts')

    def __str__(self):
        return self.email


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Awaiting payment')
        CONFIRMED = 'CONFIRMED', _('Confirmed')
        SHIPPED = 'SHIPPED', _('Shipped')
        CANCELLED = 'CANCELLED', _('Cancelled')

    # Public token so customers can view their order without logging in.
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    first_name = models.CharField(_('first name'), max_length=120)
    last_name = models.CharField(_('last name'), max_length=120, blank=True)
    email = models.EmailField(_('email'))
    phone = models.CharField(_('phone'), max_length=40, blank=True)
    address = models.CharField(_('address'), max_length=250)
    address2 = models.CharField(_('address line 2'), max_length=250, blank=True)
    city = models.CharField(_('city'), max_length=120)
    state = models.CharField(_('state'), max_length=120, blank=True)
    postal_code = models.CharField(_('postal code'), max_length=20)
    country = models.CharField(_('country'), max_length=100, default='Mexico')
    notes = models.TextField(_('notes'), blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Loyalty and coupon snapshot, so the receipt stays exact over time.
    coupon_code = models.CharField(_('coupon code'), max_length=40, blank=True)
    discount = models.DecimalField(
        _('discount (USD)'), max_digits=12, decimal_places=2, default=0
    )
    points_redeemed = models.PositiveIntegerField(_('points redeemed'), default=0)
    points_earned = models.PositiveIntegerField(_('points earned'), default=0)
    # Preferences saved at checkout so later emails use the customer's language
    # and currency even when sending from the admin.
    currency = models.CharField(max_length=3, default='USD')
    language = models.CharField(max_length=2, default='en')
    stripe_payment_intent_id = models.CharField(
        _('stripe payment intent'), max_length=255, blank=True, db_index=True
    )
    paid_at = models.DateTimeField(_('paid at'), null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created',)

    def __str__(self):
        return f'Order #{self.pk}'

    def get_absolute_url(self):
        return reverse('shop:order_detail', args=[str(self.token)])

    @property
    def item_count(self):
        return sum(item.qty for item in self.items.all())


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        related_name='items',
        on_delete=models.CASCADE,
    )
    product = models.ForeignKey(
        Product,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    # Snapshot of the data at checkout: if the product changes or is deleted,
    # the order remains exact.
    name = models.CharField(max_length=200)
    name_es = models.CharField(max_length=200, blank=True)
    slug = models.CharField(max_length=200, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    qty = models.PositiveIntegerField(default=1)
    supplier = models.CharField(max_length=120, blank=True)
    supplier_sku = models.CharField(max_length=120, blank=True)

    def __str__(self):
        return f'{self.qty} × {self.name}'

    @property
    def local_name(self):
        if get_language() == 'es' and self.name_es:
            return self.name_es
        return self.name

    @property
    def line_total(self):
        return (self.price or 0) * (self.qty or 0)


class SupplierOrder(models.Model):
    """CJ purchase order linked to a customer order.

    The customer order is the source of truth for money; this record keeps the
    supplier's ids, costs, tracking and the exact payload sent to CJ.
    """

    class Status(models.TextChoices):
        FAILED = 'FAILED', _('Failed')
        SUBMITTED = 'SUBMITTED', _('Sent to supplier')
        SHIPPED = 'SHIPPED', _('Shipped')
        DELIVERED = 'DELIVERED', _('Delivered')
        CANCELLED = 'CANCELLED', _('Cancelled by supplier')

    order = models.OneToOneField(
        Order,
        related_name='supplier_order',
        on_delete=models.CASCADE,
    )
    order_number = models.CharField(max_length=60)
    cj_order_id = models.CharField(
        _('CJ order ID'), max_length=120, blank=True, db_index=True
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.FAILED
    )
    cj_status = models.CharField(_('CJ status'), max_length=120, blank=True)
    tracking_number = models.CharField(
        _('tracking number'), max_length=120, blank=True, db_index=True
    )
    tracking_status = models.CharField(
        _('tracking status'), max_length=120, blank=True
    )
    tracking_url = models.URLField(
        _('tracking URL'), max_length=500, blank=True
    )
    logistic_name = models.CharField(_('carrier'), max_length=120, blank=True)
    cost_usd = models.DecimalField(
        _('supplier cost (USD)'), max_digits=12, decimal_places=2,
        null=True, blank=True,
    )
    error_message = models.TextField(_('error'), blank=True)
    request_payload = models.JSONField(default=dict, blank=True)
    response_payload = models.JSONField(default=dict, blank=True)
    notified_shipped = models.BooleanField(default=False, editable=False)
    submitted_at = models.DateTimeField(_('submitted at'), null=True, blank=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-updated',)
        verbose_name = _('supplier order')
        verbose_name_plural = _('supplier orders')

    def __str__(self):
        return f'CJ order for #{self.order_id}'