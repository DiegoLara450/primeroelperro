import logging

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Min, Q
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import get_language, gettext as _
from django.views.decorators.csrf import csrf_exempt

from . import cart, rewards, seo, stripe_payments
from .email import send_order_created
from .forms import CheckoutForm
from .models import Category, Order, OrderItem, Product
from .templatetags.currency import money

logger = logging.getLogger(__name__)


def product_list(request, category_slug=None):
    query = (request.GET.get('q') or '').strip()
    category = None
    categories = Category.objects.all()

    products = Product.objects.filter(available=True)

    # Home page sections
    destacados = Product.objects.filter(
        category__slug='destacados',
        available=True,
    )
    perros = Product.objects.filter(
        category__slug='perros',
        available=True,
    )
    gatos = Product.objects.filter(
        category__slug='gatos',
        available=True,
    )
    rebajas = Product.objects.filter(
        available=True,
        sale_price__isnull=False,
        sale_price__lt=F('price'),
    )
    # Product with the biggest discount for the home promo banner.
    rebaja_destacada = max(
        rebajas, key=lambda product: product.discount_percent, default=None
    )
    # Real shipping data from the supplier CSV, shown in the trust strip.
    shipping_from = Product.objects.filter(
        available=True, shipping_estimate__gt=0
    ).aggregate(value=Min('shipping_estimate'))['value']

    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(name_es__icontains=query)
            | Q(description__icontains=query)
            | Q(description_es__icontains=query)
        )
    elif category_slug:
        category = get_object_or_404(Category, slug=category_slug)
        products = products.filter(category=category)

    return render(
        request,
        'shop/product/list.html',
        {
            'category': category,
            'categories': categories,
            'products': products,
            'destacados': destacados,
            'perros': perros,
            'gatos': gatos,
            'rebajas': rebajas,
            'rebaja_destacada': rebaja_destacada,
            'shipping_from': shipping_from,
            'query': query,
        },
    )


def product_detail(request, id, slug):
    product = get_object_or_404(
        Product,
        id=id,
        slug=slug,
        available=True,
    )
    related = Product.objects.filter(
        category=product.category,
        available=True,
    ).exclude(pk=product.pk)[:4]

    return render(
        request,
        'shop/product/detail.html',
        {
            'product': product,
            'related': related,
            'product_schema': seo.product_schema(product, request),
        },
    )


def sale_list(request):
    products = Product.objects.filter(
        available=True,
        sale_price__isnull=False,
        sale_price__lt=F('price'),
    )
    return render(request, 'shop/product/sale.html', {'products': products})


def cart_detail(request):
    current_cart = cart.get_cart(request)
    return render(
        request,
        'shop/cart/detail.html',
        {'cart': current_cart, 'offer': rewards.summary(request, current_cart)},
    )


def cart_add(request, product_id):
    if request.method != 'POST':
        return redirect('shop:cart_detail')

    product = get_object_or_404(Product, id=product_id, available=True)
    cart.add(request, product.id, request.POST.get('qty', 1))
    message = _('“%(name)s” was added to your cart.') % {
        'name': product.local_name
    }

    # Quick-add keeps the customer on the listing page.
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'count': cart.item_count(request),
            'message': message,
        })

    messages.success(request, message)
    return redirect('shop:cart_detail')


def cart_update(request, product_id):
    if request.method != 'POST':
        return redirect('shop:cart_detail')

    cart.update(request, product_id, request.POST.get('qty', 0))

    # The cart page saves quantities in the background and repaints the totals
    # from the server, so prices can never drift from the database.
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        current_cart = cart.get_cart(request)
        offer = rewards.summary(request, current_cart)
        line = next(
            (item for item in current_cart['lines'] if item['id'] == product_id),
            None,
        )
        currency = request.session.get('currency', 'USD')
        return JsonResponse({
            'ok': True,
            'removed': line is None,
            'qty': line['qty'] if line else 0,
            'line_total': money(line['line_total'], currency) if line else '',
            'count': current_cart['count'],
            'subtotal': money(offer['subtotal'], currency),
            'total': money(offer['total'], currency),
            'savings': money(current_cart['savings'], currency),
            'has_savings': current_cart['savings'] > 0,
            'has_coupon': offer['coupon'] is not None,
            'coupon_code': offer['coupon'].code if offer['coupon'] else '',
            'coupon_discount': money(offer['coupon_discount'], currency),
            'points_used': offer['points_used'],
            'max_points': offer['max_points'],
            'points_discount': money(offer['points_discount'], currency),
            'discount': money(offer['discount'], currency),
            'has_discount': offer['has_discount'],
        })

    return redirect('shop:cart_detail')


def cart_remove(request, product_id):
    if request.method != 'POST':
        return redirect('shop:cart_detail')

    cart.remove(request, product_id)
    messages.info(request, _('Item removed from your cart.'))
    return redirect('shop:cart_detail')


def cart_clear(request):
    if request.method != 'POST':
        return redirect('shop:cart_detail')

    cart.clear(request)
    messages.info(request, _('Your cart is now empty.'))
    return redirect('shop:cart_detail')


def coupon_apply(request):
    if request.method == 'POST':
        applied, message = rewards.set_coupon(request, request.POST.get('code', ''))
        (messages.success if applied else messages.error)(request, message)
    return redirect('shop:cart_detail')


def coupon_remove(request):
    if request.method == 'POST':
        rewards.remove_coupon(request)
        messages.info(request, _('Coupon removed.'))
    return redirect('shop:cart_detail')


def loyalty_save(request):
    if request.method == 'POST':
        saved, message = rewards.set_loyalty_email(
            request, request.POST.get('email', '')
        )
        (messages.success if saved else messages.error)(request, message)
        if saved:
            rewards.set_points(request, request.POST.get('points', 0))
    return redirect('shop:cart_detail')


def loyalty_remove(request):
    if request.method == 'POST':
        rewards.remove_points(request)
        messages.info(request, _('Points removed.'))
    return redirect('shop:cart_detail')


def _order_from_checkout(request, form, current_cart):
    """Persist the order and apply coupon/points exactly once."""
    email = rewards.normalize_email(form.cleaned_data.get('email'))
    offer = rewards.summary(request, current_cart)

    # Points belong to the email used at checkout. If the customer changes it,
    # drop the redemption instead of discounting a different account.
    if offer['email'] and offer['email'] != email:
        request.session.pop(rewards.POINTS_KEY, None)
        offer = rewards.summary(request, current_cart)

    order = form.save(commit=False)
    order.total = offer['total']
    order.discount = offer['discount']
    order.coupon_code = offer['coupon'].code if offer['coupon'] else ''
    order.points_redeemed = offer['points_used']
    order.currency = request.session.get('currency', 'USD')
    order.language = get_language() or 'en'

    with transaction.atomic():
        order.save()
        for item in current_cart['lines']:
            OrderItem.objects.create(
                order=order,
                product_id=item['id'],
                name=item['name'],
                name_es=item.get('name_es', ''),
                slug=item['slug'],
                price=item['price'],
                qty=item['qty'],
                supplier=item['supplier'],
                supplier_sku=item['supplier_sku'],
            )
        rewards.consume_benefits(order, offer)

    request.session.pop(rewards.COUPON_KEY, None)
    request.session.pop(rewards.POINTS_KEY, None)
    return order


def _start_stripe_checkout(request, order, current_cart):
    """Create the PaymentIntent and hand its client secret to Stripe.js."""
    if not stripe_payments.is_enabled():
        rewards.release_order_benefits(order)
        order.delete()
        return JsonResponse({
            'ok': False,
            'error': _('Online payments are not available right now.'),
        }, status=503)

    try:
        intent = stripe_payments.create_payment_intent(order)
    except Exception:
        logger.exception('Could not create Stripe PaymentIntent for #%s', order.pk)
        rewards.release_order_benefits(order)
        order.delete()
        return JsonResponse({
            'ok': False,
            'error': _('Could not start the payment. Please try again.'),
        }, status=502)

    order.stripe_payment_intent_id = intent.id
    order.save(update_fields=['stripe_payment_intent_id', 'updated'])
    cart.clear(request)
    transaction.on_commit(lambda: send_order_created(order))

    return JsonResponse({
        'ok': True,
        'client_secret': intent.client_secret,
        'order_token': str(order.token),
        'status_url': reverse('shop:stripe_payment_status', args=[order.token]),
        'return_url': (
            request.build_absolute_uri(order.get_absolute_url())
            + '?payment=return'
        ),
    })


def checkout(request):
    current_cart = cart.get_cart(request)
    if not current_cart['lines']:
        messages.info(request, _('Your cart is empty.'))
        return redirect('shop:cart_detail')

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            order = _order_from_checkout(request, form, current_cart)

            # The embedded payment is progressive enhancement: no JS, or the
            # "confirm manually" button, keeps the original checkout flow.
            wants_stripe = (
                request.headers.get('x-requested-with') == 'XMLHttpRequest'
                and 'manual' not in request.POST
            )
            if wants_stripe:
                return _start_stripe_checkout(request, order, current_cart)

            cart.clear(request)
            transaction.on_commit(lambda: send_order_created(order))
            messages.success(
                request,
                _('Order #%(id)s confirmed! Please save this page.')
                % {'id': order.pk},
            )
            return redirect('shop:order_detail', token=order.token)
    else:
        form = CheckoutForm(
            initial={'email': request.session.get(rewards.LOYALTY_EMAIL_KEY, '')}
        )

    return render(
        request,
        'shop/checkout/checkout.html',
        {
            'cart': current_cart,
            'offer': rewards.summary(request, current_cart),
            'form': form,
        },
    )


def pay_order(request, token):
    """Payment page for an order that was placed but not paid yet.

    Reuses the embedded checkout: card data still goes straight to Stripe. An
    existing PaymentIntent is reused so a customer never creates two charges.
    """
    order = get_object_or_404(Order, token=token)

    if order.status != Order.Status.PENDING:
        messages.info(request, _('This order has already been paid or confirmed.'))
        return redirect('shop:order_detail', token=order.token)

    if not (settings.STRIPE_PUBLISHABLE_KEY and settings.STRIPE_SECRET_KEY):
        messages.info(request, _('Online payments are not available right now.'))
        return redirect('shop:order_detail', token=order.token)

    if request.method == 'POST':
        if request.headers.get('x-requested-with') != 'XMLHttpRequest':
            return JsonResponse({
                'ok': False,
                'error': _('Invalid request.'),
            }, status=405)

        try:
            if order.stripe_payment_intent_id:
                intent = stripe_payments.retrieve_payment_intent(
                    order.stripe_payment_intent_id
                )
                if getattr(intent, 'status', None) == 'succeeded':
                    stripe_payments.confirm_paid_order(order, intent.id)
                    return JsonResponse({
                        'ok': True,
                        'redirect': order.get_absolute_url(),
                    })
                client_secret = getattr(intent, 'client_secret', '')
                if not client_secret:
                    intent = stripe_payments.create_payment_intent(order)
                    order.stripe_payment_intent_id = intent.id
                    order.save(
                        update_fields=['stripe_payment_intent_id', 'updated']
                    )
                    client_secret = intent.client_secret
            else:
                intent = stripe_payments.create_payment_intent(order)
                order.stripe_payment_intent_id = intent.id
                order.save(update_fields=['stripe_payment_intent_id', 'updated'])
                client_secret = intent.client_secret
        except Exception:
            logger.exception('Could not start payment for order #%s', order.pk)
            return JsonResponse({
                'ok': False,
                'error': _('Could not start the payment. Please try again.'),
            }, status=502)

        return JsonResponse({
            'ok': True,
            'client_secret': client_secret,
            'status_url': reverse(
                'shop:stripe_payment_status', args=[order.token]
            ),
            'return_url': (
                request.build_absolute_uri(order.get_absolute_url())
                + '?payment=return'
            ),
        })

    return render(request, 'shop/checkout/pay.html', {'order': order})


def stripe_payment_status(request, token):
    """Client-side confirmation result, double-checked against Stripe."""
    if request.method != 'POST':
        return JsonResponse({
            'ok': False,
            'error': _('Invalid request.'),
        }, status=405)

    order = get_object_or_404(Order, token=token)
    if not order.stripe_payment_intent_id:
        return JsonResponse({
            'ok': False,
            'error': _('Payment could not be verified.'),
        }, status=400)

    try:
        intent = stripe_payments.retrieve_payment_intent(
            order.stripe_payment_intent_id
        )
    except Exception:
        logger.exception('Could not retrieve PaymentIntent for #%s', order.pk)
        return JsonResponse({
            'ok': False,
            'error': _('Payment could not be verified.'),
        }, status=502)

    if (
        getattr(intent, 'status', None) != 'succeeded'
        or not stripe_payments.intent_matches_order(intent, order)
    ):
        return JsonResponse({
            'ok': False,
            'error': _('Payment not completed yet.'),
        }, status=409)

    stripe_payments.confirm_paid_order(order, intent.id)
    return JsonResponse({'ok': True, 'redirect': order.get_absolute_url()})


@csrf_exempt
def stripe_webhook(request):
    """Authoritative payment confirmation. Never trust the browser alone."""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': _('Invalid request.')}, status=405)

    if not settings.STRIPE_WEBHOOK_SECRET:
        return JsonResponse({
            'ok': False,
            'error': _('Webhook is not configured.'),
        }, status=503)

    try:
        event = stripe_payments.construct_webhook_event(
            request.body, request.headers.get('Stripe-Signature')
        )
    except Exception:
        logger.exception('Invalid Stripe webhook signature')
        return JsonResponse({
            'ok': False,
            'error': _('Invalid webhook signature.'),
        }, status=400)

    event_type = event['type']
    if event_type in {'payment_intent.succeeded', 'payment_intent.payment_failed'}:
        intent = event['data']['object']
        order = stripe_payments.find_order_for_intent(intent)

        if order and event_type == 'payment_intent.succeeded':
            if stripe_payments.intent_matches_order(intent, order):
                stripe_payments.confirm_paid_order(order, intent['id'])
        elif order:
            logger.info('Stripe payment failed for order #%s', order.pk)

    return JsonResponse({'received': True})


def order_detail(request, token):
    order = get_object_or_404(Order, token=token)
    supplier_order = getattr(order, 'supplier_order', None)
    return render(
        request,
        'shop/checkout/detail.html',
        {'order': order, 'supplier_order': supplier_order},
    )
