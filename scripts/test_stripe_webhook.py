"""Send a real, HMAC-signed Stripe event to the local webhook endpoint.

Usage:
    python scripts/test_stripe_webhook.py pi_XXXX

It uses STRIPE_WEBHOOK_SECRET from .env and looks up the order in the local
database, so it exercises the same verification path as a real Stripe event.
"""

import hashlib
import hmac
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'primeroelperro.settings')

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from shop.models import Order  # noqa: E402
from shop.stripe_payments import amount_for_order  # noqa: E402


def main():
    if not settings.STRIPE_WEBHOOK_SECRET:
        print('Falta STRIPE_WEBHOOK_SECRET en .env')
        return 1

    intent_id = sys.argv[1] if len(sys.argv) > 1 else ''
    if not intent_id:
        print('Uso: python scripts/test_stripe_webhook.py pi_XXXX')
        return 1

    order = Order.objects.filter(stripe_payment_intent_id=intent_id).first()
    if not order:
        print(f'No hay pedido con PaymentIntent {intent_id}')
        return 1

    event = {
        'id': 'evt_local_test',
        'type': 'payment_intent.succeeded',
        'data': {
            'object': {
                'id': intent_id,
                'object': 'payment_intent',
                'amount': amount_for_order(order),
                'currency': order.currency.lower(),
                'status': 'succeeded',
                'metadata': {
                    'order_id': str(order.pk),
                    'order_token': str(order.token),
                },
            }
        },
    }

    payload = json.dumps(event, separators=(',', ':'))
    timestamp = int(time.time())
    signature = hmac.new(
        settings.STRIPE_WEBHOOK_SECRET.encode(),
        f'{timestamp}.{payload}'.encode(),
        hashlib.sha256,
    ).hexdigest()

    url = f'{settings.SITE_URL.rstrip("/")}/stripe/webhook/'
    request = urllib.request.Request(
        url,
        data=payload.encode(),
        headers={
            'Content-Type': 'application/json',
            'Stripe-Signature': f't={timestamp},v1={signature}',
        },
    )
    with urllib.request.urlopen(request) as response:
        print(response.status, response.read().decode())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
