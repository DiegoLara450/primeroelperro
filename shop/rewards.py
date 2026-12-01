"""Coupons and loyalty points.

All calculations happen in USD, the currency prices are stored in. The visitor
only sees the final amounts converted to their own currency. Coupon codes and
redeemed points live in the session until an order is created; points are
earned only once the order is actually confirmed or paid.
"""

import re
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db.models import F
from django.db.models.functions import Greatest
from django.utils import timezone
from django.utils.translation import gettext as _

from .cart import get_cart
from .models import Coupon, LoyaltyAccount, Order

COUPON_KEY = 'shop_coupon_code'
LOYALTY_EMAIL_KEY = 'shop_loyalty_email'
POINTS_KEY = 'shop_points_redeemed'

POINTS_PER_DOLLAR = 20          # 20 points = $1 USD off
MAX_POINTS_SHARE = Decimal('0.20')  # points can cover at most 20% of the cart
CENT = Decimal('0.01')

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def normalize_email(value):
    return (value or '').strip().lower()


def round_usd(value):
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def account_for(email):
    email = normalize_email(email)
    if not email:
        return None
    return LoyaltyAccount.objects.filter(email=email).first()


def tier_for(account):
    """Tier gives a points multiplier on future purchases."""
    lifetime = account.lifetime_points if account else 0
    if lifetime >= 500:
        return {'name': _('Gold'), 'multiplier': Decimal('1.5')}
    if lifetime >= 100:
        return {'name': _('Silver'), 'multiplier': Decimal('1.25')}
    return {'name': _('Bronze'), 'multiplier': Decimal('1')}


def points_value(points):
    return round_usd(Decimal(points or 0) / POINTS_PER_DOLLAR)


def summary(request, current_cart=None):
    """Everything the cart/checkout need to show, with session cleanup.

    Invalid coupons and unredeemable points are removed instead of silently
    changing the price, so the displayed total is always the charged total.
    """
    current_cart = current_cart if current_cart is not None else get_cart(request)
    subtotal = Decimal(str(current_cart.get('subtotal') or 0))

    coupon = None
    coupon_error = ''
    coupon_discount = Decimal('0')
    code = request.session.get(COUPON_KEY)
    if code:
        coupon = Coupon.objects.filter(code=code).first()
        if coupon is None:
            request.session.pop(COUPON_KEY, None)
            coupon_error = _('This coupon code is not valid.')
        else:
            valid, reason = coupon.is_valid(subtotal)
            if valid:
                coupon_discount = coupon.discount_for(subtotal)
            else:
                request.session.pop(COUPON_KEY, None)
                coupon_error = reason
                coupon = None

    email = normalize_email(request.session.get(LOYALTY_EMAIL_KEY))
    account = account_for(email)
    tier = tier_for(account)
    available = account.points if account else 0
    max_points = int(
        (subtotal * MAX_POINTS_SHARE * POINTS_PER_DOLLAR).to_integral_value(
            rounding=ROUND_DOWN
        )
    )
    max_points = min(max_points, available)

    points_used = 0
    try:
        points_used = max(0, int(request.session.get(POINTS_KEY, 0)))
    except (TypeError, ValueError):
        points_used = 0
    if points_used > max_points:
        points_used = max_points
        if points_used:
            request.session[POINTS_KEY] = points_used
        else:
            request.session.pop(POINTS_KEY, None)

    remaining = max(Decimal('0'), subtotal - coupon_discount)
    points_discount = min(points_value(points_used), remaining)
    # Keep the point amount consistent if the coupon left less room.
    points_used = min(points_used, int(points_discount * POINTS_PER_DOLLAR))
    if points_used == 0:
        request.session.pop(POINTS_KEY, None)

    discount = round_usd(coupon_discount + points_discount)
    total = max(Decimal('0'), round_usd(subtotal - discount))

    return {
        'subtotal': round_usd(subtotal),
        'coupon': coupon,
        'coupon_error': coupon_error,
        'coupon_discount': round_usd(coupon_discount),
        'email': email,
        'account': account,
        'tier': tier,
        'available_points': available,
        'max_points': max_points,
        'points_used': points_used,
        'points_discount': round_usd(points_discount),
        'discount': discount,
        'total': total,
        'has_discount': discount > 0,
    }


def set_coupon(request, code):
    """Validate and store a coupon in the session."""
    code = (code or '').strip().upper()
    if not code:
        return False, _('Enter a coupon code.')

    coupon = Coupon.objects.filter(code=code).first()
    if coupon is None:
        return False, _('This coupon code is not valid.')

    current_cart = get_cart(request)
    valid, reason = coupon.is_valid(current_cart['subtotal'])
    if not valid:
        return False, reason

    request.session[COUPON_KEY] = coupon.code
    return True, _('Coupon %(code)s applied.') % {'code': coupon.code}


def remove_coupon(request):
    request.session.pop(COUPON_KEY, None)


def set_loyalty_email(request, email):
    email = normalize_email(email)
    if not EMAIL_RE.match(email):
        return False, _('Enter a valid email to see your points.')
    try:
        validate_email(email)
    except ValidationError:
        return False, _('Enter a valid email to see your points.')

    request.session[LOYALTY_EMAIL_KEY] = email
    request.session.pop(POINTS_KEY, None)
    account = account_for(email)
    if account is None or account.points <= 0:
        return True, _('No points yet for this email.')
    return True, _('You have %(points)s points available.') % {
        'points': account.points
    }


def set_points(request, points):
    """Store how many points the customer wants to spend."""
    if not request.session.get(LOYALTY_EMAIL_KEY):
        return False, _('Enter a valid email to see your points.')

    try:
        points = max(0, int(points))
    except (TypeError, ValueError):
        points = 0

    data = summary(request)
    if points == 0:
        request.session.pop(POINTS_KEY, None)
        return True, _('Points removed.')

    if not data['available_points']:
        return False, _('No points yet for this email.')
    if points > data['max_points']:
        points = data['max_points']

    if points:
        request.session[POINTS_KEY] = points
        return True, _('%(points)s points will be used on this order.') % {
            'points': points
        }
    request.session.pop(POINTS_KEY, None)
    return True, _('You cannot use more than %(points)s points on this order.') % {
        'points': data['max_points']
    }


def remove_points(request):
    request.session.pop(POINTS_KEY, None)


def consume_benefits(order, data):
    """Deduct redeemed points and count the coupon once, at order creation."""
    if data['points_used'] and data['email']:
        LoyaltyAccount.objects.filter(email=data['email']).update(
            points=F('points') - data['points_used']
        )
    if data['coupon'] is not None:
        Coupon.objects.filter(pk=data['coupon'].pk).update(uses=F('uses') + 1)


def release_order_benefits(order):
    """Give back benefits when an order is discarded before being paid."""
    if order.points_redeemed and order.email:
        email = normalize_email(order.email)
        account, _ = LoyaltyAccount.objects.get_or_create(
            email=email, defaults={'points': 0, 'lifetime_points': 0}
        )
        LoyaltyAccount.objects.filter(pk=account.pk).update(
            points=F('points') + order.points_redeemed
        )
    if order.coupon_code:
        Coupon.objects.filter(code=order.coupon_code).update(
            uses=Greatest(F('uses') - 1, 0)
        )


def award_for_order(order):
    """Award points once, when an order becomes confirmed or shipped."""
    if order.points_earned or order.status not in {
        Order.Status.CONFIRMED,
        Order.Status.SHIPPED,
    }:
        return 0

    email = normalize_email(order.email)
    if not email:
        return 0

    account = account_for(email)
    multiplier = tier_for(account)['multiplier']
    base = Decimal(str(order.total or 0))
    points = int(
        (base * multiplier).to_integral_value(rounding=ROUND_DOWN)
    )
    points = max(0, points)

    changed = Order.objects.filter(pk=order.pk, points_earned=0).update(
        points_earned=points, updated=timezone.now()
    )
    if not changed:
        return 0

    if account:
        LoyaltyAccount.objects.filter(pk=account.pk).update(
            points=F('points') + points,
            lifetime_points=F('lifetime_points') + points,
        )
    else:
        LoyaltyAccount.objects.create(
            email=email, points=points, lifetime_points=points
        )
    order.points_earned = points
    return points
