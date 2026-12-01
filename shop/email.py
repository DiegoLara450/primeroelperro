"""Customer emails for orders.

The language and currency are saved on the order at checkout, so messages sent
later from the admin use the same preferences as the customer saw.
"""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext_lazy as _, override

from .models import Order, SupplierOrder

logger = logging.getLogger(__name__)

SUBJECT_CREATED = _('Your order #%(id)s at Primero el Perro')
SUBJECT_STATUS = _('Update on your order #%(id)s')


def _send(order, template, subject_template):
    language = order.language if order.language in {'es', 'en'} else 'en'
    with override(language):
        subject = str(subject_template % {'id': order.pk})

        # A payment link is only useful while the order is unpaid and Stripe is
        # configured. Otherwise the receipt just shows the order page.
        pay_url = ''
        if (
            order.status == Order.Status.PENDING
            and settings.STRIPE_PUBLISHABLE_KEY
            and settings.STRIPE_SECRET_KEY
        ):
            pay_url = (
                f'{settings.SITE_URL.rstrip("/")}'
                f'{reverse("shop:pay_order", args=[order.token])}'
            )

        context = {
            'order': order,
            'supplier_order': SupplierOrder.objects.filter(order=order).first(),
            'order_url': f'{settings.SITE_URL}{order.get_absolute_url()}',
            'pay_url': pay_url,
        }
        text_body = render_to_string(f'shop/email/{template}.txt', context)
        html_body = render_to_string(f'shop/email/{template}.html', context)

    message = EmailMultiAlternatives(
        subject,
        text_body,
        settings.DEFAULT_FROM_EMAIL,
        [order.email],
    )
    message.attach_alternative(html_body, 'text/html')
    try:
        message.send(using='default')
    except Exception:
        # Email problems must never break checkout or an admin action.
        logger.exception('Could not send email for order #%s', order.pk)


def send_order_created(order):
    """Receipt sent right after the customer places the order."""
    _send(order, 'order_created', SUBJECT_CREATED)


def send_order_status(order):
    """Sent when the admin confirms, ships or cancels an order."""
    _send(order, 'order_status', SUBJECT_STATUS)
