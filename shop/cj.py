"""CJ Dropshipping operations: supplier orders, stock and tracking.

Everything here is optional. Without CJ credentials the store works exactly as
before; with them, a confirmed order can be sent to CJ, variants/stock can be
synced and tracking numbers are pulled back into the store.

Only real CJ API v2 endpoints are used. `payType=3` creates the order without
charging the CJ balance by default, so a failed payment never creates a real
purchase order. All money values in our database are USD.
"""

import json
import logging
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils import timezone

from . import region, rewards
from .email import send_order_status
from .models import Order, Product, SupplierOrder

logger = logging.getLogger(__name__)

TOKEN_PATH = '/api2.0/v1/authentication/getAccessToken'
PRODUCT_PATH = '/api2.0/v1/product/query'
CREATE_ORDER_PATH = '/api2.0/v1/shopping/order/createOrderV2'
ORDER_DETAIL_PATH = '/api2.0/v1/shopping/order/getOrderDetail'
TRACK_INFO_PATH = '/api2.0/v1/logistic/trackInfo'

_TOKEN = {'value': '', 'expires': 0}


class CJError(Exception):
    """A CJ API call failed or returned unusable data."""


def is_enabled():
    """True when CJ credentials are configured."""
    return bool(settings.CJ_API_KEY or settings.CJ_ACCESS_TOKEN)


def _http(method, path, payload=None, params=None, token=None):
    """Perform one JSON request against CJ and return its `data` node."""
    url = settings.CJ_API_BASE + path
    if params:
        url += '?' + urlencode({k: v for k, v in params.items() if v not in (None, '')})

    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if token:
        headers['CJ-Access-Token'] = token
    body = json.dumps(payload).encode('utf-8') if payload is not None else None
    request = Request(url, data=body, headers=headers, method=method)

    try:
        with urlopen(request, timeout=settings.CJ_TIMEOUT) as response:
            result = json.loads(response.read().decode('utf-8'))
    except HTTPError as exc:
        detail = exc.read().decode('utf-8', 'ignore')[:500]
        raise CJError(f'HTTP {exc.code}: {detail}') from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise CJError(str(exc)) from exc

    if not isinstance(result, dict) or result.get('code') != 200:
        raise CJError(
            f"{result.get('message', 'CJ error')} "
            f"(code {result.get('code')}, requestId {result.get('requestId')})"
            if isinstance(result, dict) else 'CJ returned an invalid response'
        )
    if result.get('result') is False:
        raise CJError(
            f"{result.get('message', 'CJ error')} "
            f"(code {result.get('code')}, requestId {result.get('requestId')})"
        )
    return result.get('data')


def _token(force=False):
    """Get and cache a CJ access token; refresh shortly before it expires."""
    if settings.CJ_ACCESS_TOKEN:
        return settings.CJ_ACCESS_TOKEN
    if not settings.CJ_API_KEY:
        raise CJError('CJ API key is not configured.')

    now = time.time()
    if not force and _TOKEN['value'] and _TOKEN['expires'] > now + 60:
        return _TOKEN['value']

    data = _http('POST', TOKEN_PATH, payload={'apiKey': settings.CJ_API_KEY})
    token = (data or {}).get('accessToken')
    if not token:
        raise CJError('CJ did not return an access token.')

    expires = now + 3600
    raw_expiry = (data or {}).get('accessTokenExpiryDate')
    if raw_expiry:
        try:
            expires = datetime.fromisoformat(
                str(raw_expiry).replace('Z', '+00:00')
            ).timestamp()
        except ValueError:
            pass
    _TOKEN['value'] = token
    _TOKEN['expires'] = expires - 300
    return token


def _call(method, path, payload=None, params=None):
    """Call a CJ endpoint, retrying once with a fresh token if needed."""
    token = _token()
    try:
        return _http(method, path, payload=payload, params=params, token=token)
    except CJError as exc:
        message = str(exc).lower()
        auth_errors = ('token', '1601', '401', 'unauthorized', 'expired')
        if not any(word in message for word in auth_errors):
            raise
        token = _token(force=True)
        return _http(method, path, payload=payload, params=params, token=token)


def _country_code(value):
    """Turn the free-text checkout country into a two-letter CJ code."""
    code = region.valid_code(value)
    if code:
        return code
    text = (value or '').strip().lower()
    for code, name in region.COUNTRY_NAMES.items():
        spanish = region.COUNTRY_NAMES_ES.get(code, '')
        if text in {name.lower(), spanish.lower()}:
            return code
    return settings.CJ_DESTINATION_COUNTRY


def _decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _variant_stock(variant):
    """Sum CJ inventory for the configured country, or all countries."""
    country = settings.CJ_STOCK_COUNTRY
    total = 0
    found = False
    for inventory in variant.get('inventories') or []:
        if country and inventory.get('countryCode') != country:
            continue
        value = inventory.get('totalInventory')
        if value is None:
            continue
        found = True
        try:
            total += int(value or 0)
        except (TypeError, ValueError):
            continue
    return total if found else None


def resolve_product(product, refresh=False):
    """Find and save the CJ variant behind a product SKU.

    Our catalog stores product SPUs (``CJJJCWMY00030``). CJ orders need a
    variant, so we query the product once and keep the resolved vid/SKU.
    """
    if not product.supplier_sku:
        raise CJError(f'Product #{product.pk} has no CJ SKU.')
    if not refresh and product.supplier_vid:
        return product

    try:
        data = _call(
            'GET', PRODUCT_PATH,
            params={'productSku': product.supplier_sku},
        )
    except CJError:
        data = _call(
            'GET', PRODUCT_PATH,
            params={'variantSku': product.supplier_sku},
        )

    variants = (data or {}).get('variants') or []
    if not variants:
        raise CJError(f'CJ returned no variants for {product.supplier_sku}.')

    variant = None
    if product.supplier_vid:
        variant = next(
            (item for item in variants
             if str(item.get('vid') or '') == product.supplier_vid),
            None,
        )
    if variant is None:
        variant = next(
            (item for item in variants if (_variant_stock(item) or 0) > 0),
            variants[0],
        )

    product.supplier_variant_sku = str(variant.get('variantSku') or '')[:120]
    product.supplier_vid = str(variant.get('vid') or '')[:120]
    product.stock = _variant_stock(variant)
    product.stock_checked_at = timezone.now()
    product.save(update_fields=[
        'supplier_variant_sku', 'supplier_vid', 'stock', 'stock_checked_at',
    ])
    return product


def sync_products(products=None):
    """Refresh variants and stock. Returns (updated, disabled, errors)."""
    if products is None:
        queryset = Product.objects.exclude(supplier_sku='')
    elif hasattr(products, 'exclude'):
        queryset = products.exclude(supplier_sku='')
    else:
        queryset = [item for item in products if item.supplier_sku]
    updated = disabled = 0
    errors = []
    for product in queryset:
        try:
            resolve_product(product, refresh=True)
        except CJError as exc:
            errors.append(f'{product.supplier_sku}: {exc}')
            logger.warning('CJ stock sync failed for product #%s: %s', product.pk, exc)
            continue

        changes = []
        if product.stock is not None:
            if product.stock <= 0 and product.available:
                product.available = False
                product.disabled_by_stock = True
                disabled += 1
                changes = ['available', 'disabled_by_stock']
            elif product.stock > 0 and product.disabled_by_stock:
                product.available = True
                product.disabled_by_stock = False
                changes = ['available', 'disabled_by_stock']
        if changes:
            product.save(update_fields=changes)
        updated += 1
    return updated, disabled, errors


def _order_payload(order, lines):
    payload = {
        'orderNumber': f'PEP-{order.pk}',
        'shippingCountryCode': _country_code(order.country),
        'shippingCountry': (order.country or '')[:50],
        'shippingProvince': (order.state or order.city or '')[:50],
        'shippingCity': (order.city or '')[:50],
        'shippingCustomerName': f'{order.first_name} {order.last_name}'.strip()[:50],
        'shippingAddress': (order.address or '')[:500],
        'shippingAddress2': (order.address2 or '')[:500],
        'shippingZip': (order.postal_code or '')[:20],
        'shippingPhone': (order.phone or '')[:20],
        'email': (order.email or '')[:50],
        'remark': (order.notes or '')[:500],
        'payType': settings.CJ_PAY_TYPE,
        'logisticName': settings.CJ_LOGISTIC_NAME,
        'fromCountryCode': settings.CJ_FROM_COUNTRY,
        'orderFlow': 1,
        'isSandbox': 1 if settings.CJ_SANDBOX else 0,
        'shopAmount': str(order.total or 0),
        'products': lines,
    }
    if order.created:
        payload['storeOrderTime'] = int(order.created.timestamp())
    return payload


def create_order(order):
    """Create a CJ purchase order once and store the exact payload/response."""
    existing = SupplierOrder.objects.filter(order=order).first()
    if existing and existing.cj_order_id:
        return existing
    if not is_enabled():
        raise CJError('CJ credentials are not configured.')

    items = list(order.items.all())
    if not items:
        raise CJError(f'Order #{order.pk} has no items.')

    lines = []
    for item in items:
        product = item.product
        if product:
            try:
                resolve_product(product)
            except CJError as exc:
                logger.warning('Using stored SKU for #%s: %s', item.pk, exc)
        vid = (product.supplier_vid if product else '') or ''
        sku = (
            (product.supplier_variant_sku if product else '')
            or item.supplier_sku
        )
        if not vid and not sku:
            raise CJError(f'Item "{item.name}" has no CJ SKU.')
        line = {'quantity': item.qty, 'storeLineItemId': str(item.pk)}
        if item.price is not None:
            line['unitPrice'] = str(item.price)
        if vid:
            line['vid'] = vid
        if sku:
            line['sku'] = sku
        lines.append(line)

    payload = _order_payload(order, lines)
    record, _ = SupplierOrder.objects.get_or_create(
        order=order,
        defaults={
            'order_number': payload['orderNumber'],
            'request_payload': payload,
        },
    )
    # Retries must send (and store) the current payload, not a stale one.
    record.order_number = payload['orderNumber']
    record.request_payload = payload
    record.save(update_fields=['order_number', 'request_payload', 'updated'])
    try:
        data = _call('POST', CREATE_ORDER_PATH, payload=payload) or {}
    except CJError as exc:
        record.error_message = str(exc)[:1000]
        record.save(update_fields=['error_message', 'updated'])
        raise

    cj_order_id = str(data.get('orderId') or '').strip()
    if not cj_order_id:
        record.response_payload = data
        record.error_message = 'CJ did not return an orderId.'
        record.save(update_fields=['response_payload', 'error_message', 'updated'])
        raise CJError('CJ did not return an orderId.')

    record.cj_order_id = cj_order_id
    record.order_number = str(data.get('orderNumber') or record.order_number)
    record.status = SupplierOrder.Status.SUBMITTED
    record.cj_status = str(data.get('orderStatus') or '')
    record.cost_usd = _decimal(data.get('actualPayment') or data.get('orderAmount'))
    record.response_payload = data
    record.error_message = ''
    record.submitted_at = timezone.now()
    record.save(update_fields=[
        'cj_order_id', 'order_number', 'status', 'cj_status', 'cost_usd',
        'response_payload', 'error_message', 'submitted_at', 'updated',
    ])
    return record


def submit_for_order(order):
    """Safe wrapper used by checkout/admin: never break the customer flow."""
    if not is_enabled() or order.status == Order.Status.CANCELLED:
        return None
    try:
        return create_order(order)
    except Exception:
        logger.exception('Could not send order #%s to CJ', order.pk)
        SupplierOrder.objects.filter(order=order, cj_order_id='').update(
            error_message='Could not send the order; review the logs and retry.'
        )
        return None


def sync_order(record):
    """Pull the latest CJ status/tracking into a supplier order."""
    if not record.cj_order_id:
        return False
    data = _call(
        'GET', ORDER_DETAIL_PATH,
        params={'orderId': record.cj_order_id},
    ) or {}

    tracking = str(data.get('trackNumber') or '').strip()
    new_tracking = bool(tracking and tracking != record.tracking_number)
    cj_status = str(data.get('orderStatus') or '').upper()
    status = SupplierOrder.Status.SUBMITTED
    if cj_status in {'DELIVERED', 'COMPLETED', 'RECEIVED', 'SUCCESS'}:
        status = SupplierOrder.Status.DELIVERED
    elif cj_status == 'CANCELLED':
        status = SupplierOrder.Status.CANCELLED
    elif tracking:
        status = SupplierOrder.Status.SHIPPED

    tracking_status = str(data.get('trackingStatus') or '')[:120]
    logistic_name = str(data.get('logisticName') or '')[:120]
    tracking_url = str(data.get('trackingUrl') or '')[:500]

    # Query Order does not include a human-readable tracking status; the
    # logistics endpoint does. A failure there must not discard the order data.
    if tracking:
        try:
            details = _call(
                'GET', TRACK_INFO_PATH, params={'trackNumber': tracking},
            ) or []
            if isinstance(details, list) and details:
                info = next(
                    (item for item in details
                     if str(item.get('trackingNumber') or '').strip() == tracking),
                    details[0],
                ) or {}
                tracking_status = str(info.get('trackingStatus') or '')[:120] or tracking_status
                logistic_name = (
                    logistic_name
                    or str(info.get('lastMileCarrier') or '')[:120]
                )
        except CJError:
            logger.info('No tracking details yet for CJ order %s', record.cj_order_id)

    record.tracking_number = tracking[:120]
    record.tracking_status = tracking_status
    record.tracking_url = tracking_url
    record.logistic_name = logistic_name
    record.cj_status = cj_status[:120]
    record.status = status
    cost = _decimal(data.get('orderAmount'))
    if cost is not None:
        record.cost_usd = cost
    record.response_payload = data
    record.error_message = ''
    record.save(update_fields=[
        'tracking_number', 'tracking_status', 'tracking_url', 'logistic_name',
        'cj_status', 'status', 'cost_usd', 'response_payload', 'error_message',
        'updated',
    ])

    if (
        tracking
        and status != SupplierOrder.Status.CANCELLED
        and not record.notified_shipped
    ):
        order = record.order
        if order.status not in {
            Order.Status.CANCELLED, Order.Status.SHIPPED,
        }:
            order.status = Order.Status.SHIPPED
            order.save(update_fields=['status', 'updated'])
            rewards.award_for_order(order)
        # send_order_status picks the tracking data from supplier_order.
        send_order_status(order)
        record.notified_shipped = True
        record.save(update_fields=['notified_shipped', 'updated'])
    return new_tracking or status == SupplierOrder.Status.DELIVERED


def sync_tracking(limit=None):
    """Poll CJ for all submitted orders. Returns (checked, with_tracking, errors)."""
    queryset = SupplierOrder.objects.exclude(cj_order_id='').exclude(
        status__in={
            SupplierOrder.Status.DELIVERED,
            SupplierOrder.Status.CANCELLED,
        }
    )
    if limit:
        queryset = queryset[:limit]
    checked = with_tracking = 0
    errors = []
    for record in queryset:
        try:
            changed = sync_order(record)
        except CJError as exc:
            errors.append(f'#{record.order_id}: {exc}')
            logger.warning('CJ tracking sync failed for #%s: %s', record.pk, exc)
            continue
        checked += 1
        if changed:
            with_tracking += 1
    return checked, with_tracking, errors
