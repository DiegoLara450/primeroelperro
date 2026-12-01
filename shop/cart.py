"""Session-based cart.

Only the product id and quantity are stored in the session. Names and prices
are always read from the database so stale or client-tampered prices cannot
be used.
"""

from .models import Product

CART_SESSION_KEY = 'primero_el_perro_cart'
MAX_QTY = 99


def _read(request):
    cart = request.session.get(CART_SESSION_KEY, [])
    if not isinstance(cart, list):
        return []

    cleaned = []
    for entry in cart:
        if not isinstance(entry, dict):
            continue
        try:
            product_id = int(entry.get('id'))
            qty = int(entry.get('qty'))
        except (TypeError, ValueError):
            continue
        if product_id > 0 and qty > 0:
            cleaned.append({'id': product_id, 'qty': min(qty, MAX_QTY)})
    return cleaned


def _write(request, cart):
    request.session[CART_SESSION_KEY] = cart
    request.session.modified = True


def add(request, product_id, qty=1):
    cart = _read(request)
    try:
        qty = max(1, min(int(qty), MAX_QTY))
    except (TypeError, ValueError):
        qty = 1

    for entry in cart:
        if entry['id'] == product_id:
            entry['qty'] = min(entry['qty'] + qty, MAX_QTY)
            break
    else:
        cart.append({'id': product_id, 'qty': qty})

    _write(request, cart)


def update(request, product_id, qty):
    cart = _read(request)
    try:
        qty = int(qty)
    except (TypeError, ValueError):
        qty = 0

    if qty <= 0:
        remove(request, product_id)
        return

    for entry in cart:
        if entry['id'] == product_id:
            entry['qty'] = min(qty, MAX_QTY)
            break
    _write(request, cart)


def remove(request, product_id):
    cart = [entry for entry in _read(request) if entry['id'] != product_id]
    _write(request, cart)


def clear(request):
    _write(request, [])


def item_count(request):
    """Total units, without querying the database."""
    return sum(entry['qty'] for entry in _read(request))


def get_cart(request):
    """Return items resolved from the database, with subtotal and units."""
    cart = _read(request)
    if not cart:
        return {'lines': [], 'subtotal': 0, 'count': 0, 'savings': 0}

    ids = [entry['id'] for entry in cart]
    products = {
        product.id: product
        for product in Product.objects.filter(id__in=ids, available=True)
    }

    items = []
    valid = []
    for entry in cart:
        product = products.get(entry['id'])
        if product is None:
            continue
        valid.append(entry)
        items.append({
            'id': product.id,
            'name': product.name,
            'name_es': product.name_es,
            'local_name': product.local_name,
            'slug': product.slug,
            'url': product.get_absolute_url(),
            'image_url': product.photo_url,
            'price': product.effective_price,
            'original_price': product.price,
            'on_sale': product.on_sale,
            'discount_percent': product.discount_percent,
            'qty': entry['qty'],
            'supplier': product.supplier,
            'supplier_sku': product.supplier_sku,
            'line_total': product.effective_price * entry['qty'],
        })

    if len(valid) != len(cart):
        _write(request, valid)

    return {
        'lines': items,
        'subtotal': sum(item['line_total'] for item in items),
        'count': sum(item['qty'] for item in items),
        'savings': sum(
            (item['original_price'] - item['price']) * item['qty']
            for item in items
        ),
    }
