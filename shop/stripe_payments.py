"""Stripe PaymentIntents for the embedded checkout.

Card details never reach Django: Stripe.js sends them directly to Stripe. This
module only creates the intent, verifies its status and marks the order paid.
"""

import logging
from decimal import Decimal, ROUND_HALF_UP

import stripe
from django.conf import settings
from django.utils import timezone

from . import cj, rewards
from .email import send_order_status
from .models import Order
from .templatetags.currency import MXN_PER_USD

logger = logging.getLogger(__name__)


def is_enabled():
    """Stripe is optional; without keys the manual checkout keeps working."""
    return bool(settings.STRIPE_PUBLISHABLE_KEY and settings.STRIPE_SECRET_KEY)


def amount_for_order(order):
    """Return the Stripe amount in the currency's smallest unit (cents)."""
    amount = Decimal(str(order.total or 0))
    currency = (order.currency or 'USD').upper()
    if currency == 'MXN':
        amount = amount * MXN_PER_USD
    minor_units = (amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return int(minor_units)


def create_payment_intent(order):
    """Create a card-only intent; no redirect-based payment methods."""
    return stripe.PaymentIntent.create(
        amount=amount_for_order(order),
        currency=(order.currency or 'USD').lower(),
        automatic_payment_methods={
            'enabled': True,
            'allow_redirects': 'never',
        },
        receipt_email=order.email,
        description=f'Primero el Perro #{order.pk}',
        metadata={
            'order_id': str(order.pk),
            'order_token': str(order.token),
        },
        api_key=settings.STRIPE_SECRET_KEY,
    )


def retrieve_payment_intent(payment_intent_id):
    return stripe.PaymentIntent.retrieve(
        payment_intent_id,
        api_key=settings.STRIPE_SECRET_KEY,
    )


def construct_webhook_event(payload, signature_header):
    return stripe.Webhook.construct_event(
        payload,
        signature_header,
        settings.STRIPE_WEBHOOK_SECRET,
    )


def find_order_for_intent(payment_intent):
    """Locate the order by stored id first, then by metadata as a fallback."""
    intent_id = getattr(payment_intent, 'id', '') or ''
    order = Order.objects.filter(stripe_payment_intent_id=intent_id).first()
    if order:
        return order

    order_id = (getattr(payment_intent, 'metadata', None) or {}).get('order_id')
    if order_id:
        return Order.objects.filter(pk=order_id).first()
    return None


def intent_matches_order(payment_intent, order):
    currency = (getattr(payment_intent, 'currency', '') or '').lower()
    amount = int(getattr(payment_intent, 'amount', 0) or 0)
    return (
        currency == (order.currency or 'USD').lower()
        and amount == amount_for_order(order)
    )


def confirm_paid_order(order, payment_intent_id=None):
    """Mark an order as paid once. Returns True only on a real state change."""
    if order.status in {Order.Status.CONFIRMED, Order.Status.SHIPPED}:
        return False

    order.status = Order.Status.CONFIRMED
    if payment_intent_id:
        order.stripe_payment_intent_id = payment_intent_id
    order.paid_at = timezone.now()
    order.save(
        update_fields=['status', 'paid_at', 'stripe_payment_intent_id', 'updated']
    )
    rewards.award_for_order(order)
    cj.submit_for_order(order)
    send_order_status(order)
    return True
