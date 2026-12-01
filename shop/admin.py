from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from . import cj, rewards
from .email import send_order_created, send_order_status
from .models import (
    Category, Coupon, LoyaltyAccount, Order, OrderItem, Product, ProductImage,
    SupplierOrder,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'name_es', 'slug')
    prepopulated_fields = {'slug': ('name',)}


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ('image', 'position', 'source_url')


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = (
        'code', 'description', 'percent', 'amount_usd', 'min_subtotal',
        'uses', 'max_uses', 'active', 'valid_until',
    )
    list_editable = ('active',)
    list_filter = ('active', 'valid_until')
    search_fields = ('code', 'description')
    readonly_fields = ('uses', 'created')
    fields = (
        'code', 'description', 'percent', 'amount_usd', 'min_subtotal',
        'max_uses', 'uses', 'active', 'valid_until', 'created',
    )


@admin.register(LoyaltyAccount)
class LoyaltyAccountAdmin(admin.ModelAdmin):
    list_display = ('email', 'points', 'lifetime_points', 'updated')
    search_fields = ('email',)
    readonly_fields = ('points', 'lifetime_points', 'created', 'updated')
    fields = ('email', 'points', 'lifetime_points', 'created', 'updated')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    actions = ('sync_stock',)
    list_display = (
        'name',
        'name_es',
        'slug',
        'price',
        'sale_price',
        'cost',
        'supplier',
        'supplier_sku',
        'stock',
        'available',
        'updated',
    )
    list_filter = ('available', 'supplier', 'created', 'updated')
    list_editable = ('price', 'sale_price', 'cost', 'available')
    search_fields = (
        'name', 'name_es', 'slug', 'description', 'description_es',
        'supplier_sku',
    )
    prepopulated_fields = {'slug': ('name',)}
    inlines = [ProductImageInline]
    fieldsets = (
        (None, {
            'fields': (
                'category',
                'name',
                'name_es',
                'slug',
                'description',
                'description_es',
                'image',
                'price',
                'sale_price',
                'available',
            )
        }),
        (_('Supplier (dropshipping)'), {
            'fields': (
                'supplier',
                'supplier_sku',
                'supplier_variant_sku',
                'supplier_vid',
                'supplier_image_url',
                'cost',
                'shipping_estimate',
                'stock',
                'stock_checked_at',
            ),
            'classes': ('collapse',),
        }),
    )

    @admin.action(description=_('Sync stock from CJ'))
    def sync_stock(self, request, queryset):
        if not cj.is_enabled():
            self.message_user(
                request, _('CJ is not configured.'), level='error'
            )
            return
        updated, disabled, errors = cj.sync_products(queryset)
        self.message_user(
            request,
            _('%(updated)s products updated; %(disabled)s are out of stock.')
            % {'updated': updated, 'disabled': disabled},
        )
        for error in errors[:5]:
            self.message_user(request, error, level='error')


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    fields = (
        'name', 'name_es', 'price', 'qty', 'line_total', 'supplier',
        'supplier_sku',
    )
    readonly_fields = (
        'name', 'name_es', 'price', 'qty', 'line_total', 'supplier',
        'supplier_sku',
    )

    @admin.display(description=_('Line total'))
    def line_total(self, obj):
        if not obj or obj.pk is None:
            return '—'
        return f'${obj.line_total}'


class SupplierOrderInline(admin.StackedInline):
    model = SupplierOrder
    extra = 0
    can_delete = False
    fields = (
        'cj_order_id', 'order_number', 'status', 'cj_status',
        'tracking_number', 'tracking_status', 'tracking_url',
        'logistic_name', 'cost_usd', 'submitted_at', 'error_message',
    )
    readonly_fields = fields


@admin.register(SupplierOrder)
class SupplierOrderAdmin(admin.ModelAdmin):
    actions = ('sync_tracking',)
    list_display = (
        'order', 'cj_order_id', 'status', 'tracking_number',
        'cost_usd', 'submitted_at', 'updated',
    )
    list_filter = ('status', 'submitted_at')
    search_fields = ('cj_order_id', 'order_number', 'tracking_number', 'order__email')
    readonly_fields = (
        'request_payload', 'response_payload', 'updated', 'notified_shipped',
    )
    fields = (
        'order', 'order_number', 'cj_order_id', 'status', 'cj_status',
        'tracking_number', 'tracking_status', 'tracking_url', 'logistic_name',
        'cost_usd', 'error_message', 'notified_shipped', 'submitted_at',
        'updated', 'request_payload', 'response_payload',
    )

    @admin.action(description=_('Sync tracking from CJ'))
    def sync_tracking(self, request, queryset):
        if not cj.is_enabled():
            self.message_user(request, _('CJ is not configured.'), level='error')
            return
        checked = 0
        for record in queryset:
            try:
                cj.sync_order(record)
                checked += 1
            except cj.CJError as exc:
                self.message_user(request, f'#{record.order_id}: {exc}', level='error')
        self.message_user(
            request, _('%(count)s supplier orders updated.') % {'count': checked}
        )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'customer',
        'email',
        'status_badge',
        'total',
        'created',
    )
    list_filter = ('status', 'created')
    search_fields = ('id', 'first_name', 'last_name', 'email', 'phone')
    readonly_fields = (
        'id', 'token', 'created', 'updated', 'total', 'item_count',
        'currency', 'language', 'stripe_payment_intent_id', 'paid_at',
        'coupon_code', 'discount', 'points_redeemed', 'points_earned',
        'supplier_info',
    )
    inlines = [OrderItemInline, SupplierOrderInline]
    actions = (
        'mark_confirmed', 'mark_shipped', 'mark_cancelled', 'resend_receipt',
        'send_to_cj',
    )

    fieldsets = (
        (_('Order'), {
            'fields': (
                'id', 'status', 'total', 'currency', 'language',
                'stripe_payment_intent_id', 'paid_at',
                'item_count', 'coupon_code', 'discount',
                'points_redeemed', 'points_earned', 'token', 'created', 'updated',
            ),
        }),
        (_('Supplier (CJ)'), {
            'fields': ('supplier_info',),
        }),
        (_('Customer'), {
            'fields': (
                'first_name', 'last_name', 'email', 'phone',
            ),
        }),
        (_('Shipping'), {
            'fields': (
                'address', 'address2', 'city', 'state', 'postal_code', 'country', 'notes',
            ),
        }),
    )

    @admin.display(description=_('Customer'))
    def customer(self, obj):
        return f'{obj.first_name} {obj.last_name}'.strip()

    @admin.display(description=_('CJ order'))
    def supplier_info(self, obj):
        record = getattr(obj, 'supplier_order', None)
        if not record or not record.cj_order_id:
            return '—'
        parts = [record.cj_order_id]
        if record.tracking_number:
            parts.append(record.tracking_number)
        return ' · '.join(parts)

    @admin.display(description=_('Status'))
    def status_badge(self, obj):
        return format_html(
            '<span style="color:{};font-weight:700">{}</span>',
            {
                'PENDING': '#a4463a',
                'CONFIRMED': '#0d6b4f',
                'SHIPPED': '#0d4f5c',
                'CANCELLED': '#777',
            }.get(obj.status, '#333'),
            obj.get_status_display(),
        )

    def _set_status(self, request, queryset, status):
        changed = []
        for order in queryset:
            if order.status == status:
                continue
            order.status = status
            order.save(update_fields=['status', 'updated'])
            changed.append(order)

        for order in changed:
            if status in {Order.Status.CONFIRMED, Order.Status.SHIPPED}:
                rewards.award_for_order(order)
                cj.submit_for_order(order)
            send_order_status(order)

        self.message_user(
            request,
            _('%(count)s orders updated; customers were notified by email.')
            % {'count': len(changed)},
        )

    @admin.action(description=_('Mark as confirmed'))
    def mark_confirmed(self, request, queryset):
        self._set_status(request, queryset, Order.Status.CONFIRMED)

    @admin.action(description=_('Mark as shipped'))
    def mark_shipped(self, request, queryset):
        self._set_status(request, queryset, Order.Status.SHIPPED)

    @admin.action(description=_('Mark as cancelled'))
    def mark_cancelled(self, request, queryset):
        self._set_status(request, queryset, Order.Status.CANCELLED)

    @admin.action(description=_('Send to CJ'))
    def send_to_cj(self, request, queryset):
        if not cj.is_enabled():
            self.message_user(request, _('CJ is not configured.'), level='error')
            return
        sent = failed = 0
        for order in queryset.exclude(status=Order.Status.CANCELLED):
            if cj.submit_for_order(order):
                sent += 1
            else:
                failed += 1
        self.message_user(
            request,
            _('%(sent)s orders sent to CJ; %(failed)s failed.')
            % {'sent': sent, 'failed': failed},
        )

    @admin.action(description=_('Resend receipt'))
    def resend_receipt(self, request, queryset):
        for order in queryset:
            send_order_created(order)
        self.message_user(
            request,
            _('Receipt resent to %(count)s customers.')
            % {'count': queryset.count()},
        )
