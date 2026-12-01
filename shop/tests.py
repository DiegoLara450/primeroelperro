"""Regression tests for the shop: region, cart, checkout, payments and emails."""

import json
import re
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import cart, cj, rewards, stripe_payments
from .models import (
    Category, Coupon, LoyaltyAccount, Order, OrderItem, Product, SupplierOrder,
)
from .templatetags.currency import money


class FakeStripeObject(dict):
    """Minimal stand-in for a Stripe object with attribute access."""

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key) from None


@override_settings(CJ_API_KEY='', CJ_ACCESS_TOKEN='')
class ShopTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(
            name='Dogs', name_es='Perros', slug='perros'
        )
        cls.product = Product.objects.create(
            category=cls.category,
            name='LED collar', name_es='Collar LED', slug='collar-led',
            description='A reflective collar.',
            description_es='Un collar reflectante.',
            price=Decimal('10.00'),
            supplier='CJ', supplier_sku='CJ-1',
            shipping_estimate=Decimal('4.44'),
            available=True,
        )
        cls.sale_product = Product.objects.create(
            category=cls.category,
            name='Sale toy', name_es='Juguete en rebaja', slug='juguete-rebaja',
            description='A discounted toy.',
            description_es='Un juguete con descuento.',
            price=Decimal('20.00'), sale_price=Decimal('15.00'),
            supplier='CJ', supplier_sku='CJ-2', available=True,
        )
        cls.hidden_product = Product.objects.create(
            category=cls.category,
            name='Hidden', slug='hidden', price=Decimal('5.00'),
            available=False,
        )

    def setUp(self):
        self.client = Client()
        mail.outbox.clear()

    def post(self, url, data=None, **extra):
        """POST executing on_commit hooks (emails) inside the test transaction."""
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, data or {}, **extra)

    def cart_count(self):
        entries = self.client.session.get(cart.CART_SESSION_KEY, [])
        return sum(entry.get('qty', 0) for entry in entries)

    def visit(self, params=None, **extra):
        return self.client.get('/', params or {}, **extra)

    def add_to_cart(self, product=None, qty=1, params=None):
        self.visit(params)
        self.post(
            reverse('shop:cart_add', args=[(product or self.product).id]),
            {'qty': qty},
        )

    def checkout_data(self, email='customer@example.com', **overrides):
        data = {
            'first_name': 'Ana', 'last_name': 'Pérez', 'email': email,
            'phone': '5512345678', 'address': 'Calle 1', 'address2': '',
            'city': 'CDMX', 'state': 'CDMX', 'postal_code': '06000',
            'country': 'Mexico', 'notes': '',
        }
        data.update(overrides)
        return data

    def post_checkout(self, email='customer@example.com', ajax=False, **overrides):
        extra = {}
        if ajax:
            extra = {
                'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest',
                'HTTP_ACCEPT': 'application/json',
            }
        return self.post(
            reverse('shop:checkout'),
            self.checkout_data(email=email, **overrides),
            **extra
        )

    def make_intent(self, order, status='requires_payment_method', amount=None):
        return FakeStripeObject({
            'id': f'pi_test_{order.pk}',
            'client_secret': f'pi_test_{order.pk}_secret_x',
            'status': status,
            'amount': (
                stripe_payments.amount_for_order(order) if amount is None else amount
            ),
            'currency': (order.currency or 'USD').lower(),
            'metadata': {'order_id': str(order.pk)},
        })


class RegionTests(ShopTestCase):
    def test_latam_gets_spanish_and_mxn(self):
        self.visit({'country': 'MX'})
        session = self.client.session
        self.assertEqual(session['django_language'], 'es')
        self.assertEqual(session['currency'], 'MXN')

    def test_rest_of_world_gets_english_and_usd(self):
        self.visit({'country': 'US'})
        session = self.client.session
        self.assertEqual(session['django_language'], 'en')
        self.assertEqual(session['currency'], 'USD')

    def test_manual_overrides_persist_on_next_request(self):
        self.visit({'country': 'MX', 'language': 'en', 'currency': 'USD'})
        self.visit()
        session = self.client.session
        self.assertEqual(session['django_language'], 'en')
        self.assertEqual(session['currency'], 'USD')
        self.assertEqual(session['visitor_country_code'], 'MX')

    def test_proxy_header_and_accept_language_fallbacks(self):
        self.visit({}, HTTP_CF_IPCOUNTRY='AR')
        self.assertEqual(self.client.session['currency'], 'MXN')

        other = Client()
        other.get('/', HTTP_ACCEPT_LANGUAGE='es-419')
        self.assertEqual(other.session['visitor_country_code'], 'MX')
        self.assertEqual(other.session['currency'], 'MXN')

    def test_currency_conversion_rounds_half_up(self):
        self.assertEqual(money(Decimal('10.00'), 'MXN'), '$180.00 MXN')
        self.assertEqual(money(Decimal('10.005'), 'USD'), '$10.01 USD')
        self.assertEqual(money(Decimal('4.445'), 'MXN'), '$80.01 MXN')


class CatalogTests(ShopTestCase):
    def test_spanish_names_and_descriptions(self):
        # Fresh clients: region preferences persist in the session, as intended.
        mx = Client()
        html = mx.get('/', {'country': 'MX'}).content.decode()
        self.assertIn('Collar LED', html)

        us = Client()
        html = us.get('/', {'country': 'US'}).content.decode()
        self.assertIn('LED collar', html)

    def test_sale_list_only_contains_discounted_products(self):
        response = self.client.get(reverse('shop:sale_list'))
        html = response.content.decode()
        self.assertIn('Sale toy', html)
        self.assertNotIn('LED collar', html)

    def test_unavailable_product_is_not_listed(self):
        html = self.visit().content.decode()
        self.assertNotIn('>Hidden<', html)

    def test_product_metadata_overrides_open_graph(self):
        response = self.client.get(self.product.get_absolute_url())
        html = response.content.decode()
        self.assertIn(
            'LED collar — Primero el Perro',
            html,
        )
        self.assertIn('<meta property="og:title" content="LED collar', html)

    def test_supplier_photo_is_used_without_a_local_image(self):
        photo = 'https://oss-cf.cjdropshipping.com/product/collar.jpg'
        self.product.supplier_image_url = photo
        self.product.save(update_fields=['supplier_image_url'])

        self.assertIn(photo, self.visit().content.decode())
        self.assertIn(photo, self.client.get(
            self.product.get_absolute_url()
        ).content.decode())


class CartTests(ShopTestCase):
    def test_add_update_remove_and_clear(self):
        self.add_to_cart(qty=1)
        self.assertEqual(self.cart_count(), 1)

        self.post(
            reverse('shop:cart_update', args=[self.product.id]), {'qty': 3}
        )
        self.assertEqual(self.cart_count(), 3)

        self.post(reverse('shop:cart_remove', args=[self.product.id]))
        self.assertEqual(self.cart_count(), 0)

        self.add_to_cart()
        self.post(reverse('shop:cart_clear'))
        self.assertEqual(self.cart_count(), 0)

    def test_cart_stores_only_id_and_quantity(self):
        self.add_to_cart(qty=2)
        entries = self.client.session[cart.CART_SESSION_KEY]
        self.assertEqual(entries, [{'id': self.product.id, 'qty': 2}])

    def test_quantity_is_capped(self):
        self.add_to_cart(qty=500)
        self.assertEqual(self.cart_count(), cart.MAX_QTY)

    def test_ajax_add_returns_count(self):
        self.visit()
        response = self.post(
            reverse('shop:cart_add', args=[self.product.id]),
            {'qty': 1},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 1)

    def test_ajax_update_recalculates_totals(self):
        self.add_to_cart(qty=1)
        response = self.post(
            reverse('shop:cart_update', args=[self.product.id]),
            {'qty': 3},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['ok'])
        self.assertFalse(data['removed'])
        self.assertEqual(data['qty'], 3)
        self.assertEqual(data['count'], 3)
        self.assertEqual(data['line_total'], '$30.00 USD')
        self.assertEqual(data['total'], '$30.00 USD')
        self.assertEqual(self.cart_count(), 3)

    def test_ajax_update_zero_removes_item(self):
        self.add_to_cart()
        response = self.post(
            reverse('shop:cart_update', args=[self.product.id]),
            {'qty': 0},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertTrue(response.json()['removed'])
        self.assertEqual(self.cart_count(), 0)

    def test_ajax_update_uses_visitor_currency(self):
        self.add_to_cart(params={'country': 'MX'})
        response = self.post(
            reverse('shop:cart_update', args=[self.product.id]),
            {'qty': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(response.json()['line_total'], '$360.00 MXN')
        self.assertEqual(response.json()['total'], '$360.00 MXN')

    def test_empty_cart_redirects_to_checkout(self):
        response = self.client.get(reverse('shop:checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('shop:cart_detail'))


class CheckoutTests(ShopTestCase):
    def test_manual_checkout_spanish(self):
        self.add_to_cart(params={'country': 'MX'})
        response = self.post_checkout(email='mx@example.com')
        self.assertEqual(response.status_code, 302)

        order = Order.objects.get(email='mx@example.com')
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.currency, 'MXN')
        self.assertEqual(order.language, 'es')
        self.assertEqual(order.total, Decimal('10.00'))
        self.assertEqual(order.item_count, 1)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('mx@example.com', mail.outbox[0].to)
        self.assertIn('Tu pedido', mail.outbox[0].subject)
        self.assertIn('MXN', mail.outbox[0].body)
        self.assertIn('Ver tu pedido', mail.outbox[0].body)
        self.assertNotIn('/pagar/', mail.outbox[0].body)

    def test_manual_checkout_english(self):
        self.add_to_cart(params={'country': 'US'})
        response = self.post_checkout(email='us@example.com')
        self.assertEqual(response.status_code, 302)

        order = Order.objects.get(email='us@example.com')
        self.assertEqual(order.currency, 'USD')
        self.assertEqual(order.language, 'en')
        self.assertIn('Your order', mail.outbox[0].subject)
        self.assertIn('USD', mail.outbox[0].body)

    def test_checkout_page_without_keys_stays_manual(self):
        self.add_to_cart()
        html = self.client.get(reverse('shop:checkout')).content.decode()
        self.assertNotIn('js.stripe.com', html)
        self.assertIn('data-stripe-enabled="false"', html)
        self.assertNotIn('name="manual"', html)

    @override_settings(
        STRIPE_PUBLISHABLE_KEY='pk_test_x', STRIPE_SECRET_KEY='sk_test_x'
    )
    def test_checkout_page_with_keys_offers_both_options(self):
        self.add_to_cart()
        html = self.client.get(reverse('shop:checkout')).content.decode()
        self.assertIn('js.stripe.com', html)
        self.assertIn('stripe_checkout.js', html)
        self.assertIn('data-stripe-enabled="true"', html)
        self.assertIn('name="manual"', html)

    def test_ajax_checkout_without_keys_keeps_cart(self):
        self.add_to_cart()
        before = Order.objects.count()
        response = self.post_checkout(email='nokeys@example.com', ajax=True)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['ok'], False)
        self.assertEqual(Order.objects.count(), before)
        self.assertEqual(self.cart_count(), 1)


@override_settings(
    STRIPE_PUBLISHABLE_KEY='pk_test_x',
    STRIPE_SECRET_KEY='sk_test_x',
    STRIPE_WEBHOOK_SECRET='whsec_test',
)
class StripeTests(ShopTestCase):
    def start_embedded_payment(self, email='stripe@example.com'):
        self.add_to_cart(params={'country': 'MX'})
        with patch.object(
            stripe_payments, 'create_payment_intent',
            side_effect=lambda order: self.make_intent(order),
        ):
            response = self.post_checkout(email=email, ajax=True)
        return response, Order.objects.get(email=email)

    def test_embedded_payment_starts_and_clears_cart(self):
        response, order = self.start_embedded_payment()
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['ok'])
        self.assertIn('client_secret', data)
        self.assertEqual(order.stripe_payment_intent_id, f'pi_test_{order.pk}')
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(self.cart_count(), 0)
        self.assertEqual(len(mail.outbox), 1)

    def test_client_confirmation_marks_order_paid(self):
        response, order = self.start_embedded_payment()
        status_url = response.json()['status_url']

        with patch.object(
            stripe_payments, 'retrieve_payment_intent',
            return_value=self.make_intent(order, status='succeeded'),
        ):
            confirm = self.post(status_url)

        self.assertEqual(confirm.status_code, 200)
        self.assertTrue(confirm.json()['ok'])
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertIsNotNone(order.paid_at)
        self.assertEqual(len(mail.outbox), 2)

    def test_mismatched_amount_is_rejected(self):
        response, order = self.start_embedded_payment()
        intent = self.make_intent(order, status='succeeded', amount=1)
        with patch.object(
            stripe_payments, 'retrieve_payment_intent', return_value=intent
        ):
            confirm = self.post(response.json()['status_url'])

        self.assertEqual(confirm.status_code, 409)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_webhook_confirms_and_validates_signature(self):
        _, order = self.start_embedded_payment()
        intent = self.make_intent(order)
        event = {
            'type': 'payment_intent.succeeded',
            'data': {'object': intent},
        }
        with patch.object(
            stripe_payments, 'construct_webhook_event', return_value=event
        ):
            ok = self.post(
                reverse('shop:stripe_webhook'),
                data=b'{}', content_type='application/json',
            )
        self.assertEqual(ok.status_code, 200)

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertIsNotNone(order.paid_at)

        with patch.object(
            stripe_payments, 'construct_webhook_event',
            side_effect=ValueError('bad signature'),
        ):
            with self.assertLogs('shop.views', level='ERROR'):
                bad = self.post(
                    reverse('shop:stripe_webhook'),
                    data=b'{}', content_type='application/json',
                )
        self.assertEqual(bad.status_code, 400)

    def test_confirm_paid_order_is_idempotent(self):
        _, order = self.start_embedded_payment()
        self.assertTrue(stripe_payments.confirm_paid_order(order, order.stripe_payment_intent_id))
        count = len(mail.outbox)
        self.assertFalse(stripe_payments.confirm_paid_order(order, order.stripe_payment_intent_id))
        self.assertEqual(len(mail.outbox), count)

    def test_amount_for_order_uses_mxn_conversion(self):
        order = Order(total=Decimal('10.00'), currency='MXN')
        self.assertEqual(stripe_payments.amount_for_order(order), 18000)
        order.currency = 'USD'
        self.assertEqual(stripe_payments.amount_for_order(order), 1000)

    def test_created_email_includes_payment_link(self):
        _, order = self.start_embedded_payment()
        body = mail.outbox[0].body
        self.assertIn(f'/pagar/{order.token}/', body)
        self.assertIn('Completa tu pago', body)
        self.assertIn(f'/pagar/{order.token}/', mail.outbox[0].alternatives[0][0])

    def test_pay_page_reuses_existing_payment_intent(self):
        _, order = self.start_embedded_payment()
        pay_url = reverse('shop:pay_order', args=[order.token])
        page = self.client.get(pay_url)
        self.assertEqual(page.status_code, 200)
        self.assertIn('Completa tu pago', page.content.decode())

        with patch.object(
            stripe_payments, 'create_payment_intent'
        ) as create, patch.object(
            stripe_payments, 'retrieve_payment_intent',
            return_value=self.make_intent(order),
        ) as retrieve:
            response = self.client.post(
                pay_url, HTTP_X_REQUESTED_WITH='XMLHttpRequest'
            )

        data = response.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['client_secret'], f'pi_test_{order.pk}_secret_x')
        self.assertIn('status_url', data)
        retrieve.assert_called_once_with(order.stripe_payment_intent_id)
        create.assert_not_called()

    def test_pay_page_redirects_when_order_is_already_paid(self):
        _, order = self.start_embedded_payment()
        stripe_payments.confirm_paid_order(order, order.stripe_payment_intent_id)
        response = self.client.get(
            reverse('shop:pay_order', args=[order.token])
        )
        self.assertRedirects(response, order.get_absolute_url())


class AdminEmailTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        from django.contrib.auth import get_user_model
        self.admin_user = get_user_model().objects.create_superuser(
            username='staff', email='staff@example.com', password='secret123'
        )
        self.client.force_login(self.admin_user)

    def make_order(self, email='admin@example.com', language='es'):
        return Order.objects.create(
            first_name='Ana', email=email, address='Calle 1', city='CDMX',
            postal_code='06000', country='Mexico', currency='MXN',
            language=language, total=Decimal('10.00'),
        )

    def test_status_change_notifies_customer_once(self):
        order = self.make_order()
        response = self.post(
            '/admin/shop/order/',
            {'action': 'mark_confirmed', '_selected_action': [order.pk]},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(len(mail.outbox), 1)

        self.post(
            '/admin/shop/order/',
            {'action': 'mark_confirmed', '_selected_action': [order.pk]},
            follow=True,
        )
        self.assertEqual(len(mail.outbox), 1)

    def test_resend_receipt_action(self):
        order = self.make_order(language='en')
        response = self.post(
            '/admin/shop/order/',
            {'action': 'resend_receipt', '_selected_action': [order.pk]},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Your order', mail.outbox[0].subject)


class SeoTests(ShopTestCase):
    def test_robots_txt(self):
        response = self.client.get('/robots.txt')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/plain'))
        body = response.content.decode()
        self.assertIn('Disallow: /checkout/', body)
        self.assertIn('/sitemap.xml', body)

    def test_sitemap_includes_products(self):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/xml')
        body = response.content.decode()
        self.assertIn('http://127.0.0.1:8001/', body)
        self.assertIn('http://127.0.0.1:8001' + self.product.get_absolute_url(), body)
        expected = 5 + Product.objects.filter(available=True).count()
        self.assertEqual(body.count('<loc>'), expected)

    def test_product_json_ld_uses_visitor_currency(self):
        self.visit({'country': 'MX'})
        html = self.client.get(self.product.get_absolute_url()).content.decode()
        match = re.search(
            r'<script type="application/ld\+json">(.*?)</script>',
            html, re.S,
        )
        self.assertIsNotNone(match)
        data = json.loads(match.group(1))
        self.assertEqual(data['@type'], 'Product')
        self.assertEqual(data['offers']['priceCurrency'], 'MXN')
        self.assertEqual(data['offers']['price'], '180.00')


class RewardsTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.staff = get_user_model().objects.create_superuser(
            username='rewards-staff', email='staff@example.com',
            password='secret123',
        )
        self.client.force_login(self.staff)

    def set_session(self, **values):
        session = self.client.session
        for key, value in values.items():
            session[key] = value
        session.save()

    def apply_coupon(self, code):
        return self.post(reverse('shop:coupon_apply'), {'code': code})

    def test_seed_demo_data_is_idempotent(self):
        call_command('seed_demo_data', stdout=StringIO())
        call_command('seed_demo_data', stdout=StringIO())

        self.assertTrue(
            Category.objects.filter(slug='perros', name_es='Perros').exists()
        )
        self.assertTrue(
            Category.objects.filter(slug='gatos', name_es='Gatos').exists()
        )
        self.assertEqual(
            Coupon.objects.filter(
                code__in=['BIENVENIDO', 'MASCOTA20', 'REGALO5']
            ).count(),
            3,
        )
        self.assertTrue(
            LoyaltyAccount.objects.filter(
                email='demo@primeroelperro.test', points=200
            ).exists()
        )

    def confirm(self, order):
        return self.post(
            '/admin/shop/order/',
            {'action': 'mark_confirmed', '_selected_action': [order.pk]},
            follow=True,
        )

    def test_percent_coupon_is_applied_once_to_the_order(self):
        Coupon.objects.create(code='bienvenido', percent=Decimal('10'))
        self.add_to_cart(qty=2)
        self.apply_coupon(' bienvenido ')

        self.post_checkout()
        order = Order.objects.get(email='customer@example.com')
        self.assertEqual(order.total, Decimal('18.00'))
        self.assertEqual(order.discount, Decimal('2.00'))
        self.assertEqual(order.coupon_code, 'BIENVENIDO')
        self.assertEqual(Coupon.objects.get().uses, 1)
        self.assertNotIn(rewards.COUPON_KEY, self.client.session)

    def test_fixed_coupon_requires_minimum_subtotal(self):
        Coupon.objects.create(
            code='GRANDE', amount_usd=Decimal('5'),
            min_subtotal=Decimal('100'),
        )
        self.add_to_cart()
        self.apply_coupon('GRANDE')
        self.assertNotIn(rewards.COUPON_KEY, self.client.session)

        self.post(reverse('shop:cart_update', args=[self.product.id]), {'qty': 12})
        self.apply_coupon('GRANDE')
        self.assertEqual(self.client.session[rewards.COUPON_KEY], 'GRANDE')
        html = self.client.get(reverse('shop:cart_detail')).content.decode()
        self.assertIn('-$5.00 USD', html)

    def test_coupon_usage_limit_and_expiry(self):
        Coupon.objects.create(
            code='UNA', percent=Decimal('50'), max_uses=1
        )
        self.add_to_cart(qty=2)
        self.apply_coupon('UNA')
        self.post_checkout()
        self.apply_coupon('UNA')
        self.assertNotIn(rewards.COUPON_KEY, self.client.session)

        Coupon.objects.create(
            code='VIEJO', percent=Decimal('10'),
            valid_until=timezone.now() - timedelta(days=1),
        )
        self.apply_coupon('VIEJO')
        self.assertNotIn(rewards.COUPON_KEY, self.client.session)

    def test_points_are_awarded_once_when_admin_confirms(self):
        self.add_to_cart(qty=2)
        self.post_checkout()
        order = Order.objects.get(email='customer@example.com')
        self.assertEqual(order.points_earned, 0)

        self.confirm(order)
        account = LoyaltyAccount.objects.get(email='customer@example.com')
        self.assertEqual(account.points, 20)
        self.assertEqual(account.lifetime_points, 20)
        order.refresh_from_db()
        self.assertEqual(order.points_earned, 20)
        self.assertIn('20 points', mail.outbox[-1].body)

        self.confirm(order)
        account.refresh_from_db()
        self.assertEqual(account.points, 20)

    def test_redeemed_points_and_tier_multiplier(self):
        LoyaltyAccount.objects.create(
            email='customer@example.com', points=200, lifetime_points=200,
        )
        self.set_session(**{
            rewards.LOYALTY_EMAIL_KEY: 'customer@example.com',
            rewards.POINTS_KEY: 20,
        })
        self.add_to_cart(qty=2)
        self.post_checkout()

        order = Order.objects.get(email='customer@example.com')
        self.assertEqual(order.total, Decimal('19.00'))
        self.assertEqual(order.discount, Decimal('1.00'))
        self.assertEqual(order.points_redeemed, 20)
        account = LoyaltyAccount.objects.get(email='customer@example.com')
        self.assertEqual(account.points, 180)

        self.confirm(order)
        account.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(order.points_earned, 23)  # 19 USD × 1.25 (Silver)
        self.assertEqual(account.points, 203)
        self.assertEqual(account.lifetime_points, 223)

    def test_points_are_dropped_if_checkout_email_changes(self):
        LoyaltyAccount.objects.create(
            email='other@example.com', points=200, lifetime_points=200,
        )
        self.set_session(**{
            rewards.LOYALTY_EMAIL_KEY: 'other@example.com',
            rewards.POINTS_KEY: 20,
        })
        self.add_to_cart(qty=2)
        self.post_checkout(email='customer@example.com')

        order = Order.objects.get(email='customer@example.com')
        self.assertEqual(order.total, Decimal('20.00'))
        self.assertEqual(order.points_redeemed, 0)
        account = LoyaltyAccount.objects.get(email='other@example.com')
        self.assertEqual(account.points, 200)

    def test_points_cannot_cover_more_than_twenty_percent(self):
        LoyaltyAccount.objects.create(
            email='customer@example.com', points=1000, lifetime_points=1000,
        )
        self.set_session(**{
            rewards.LOYALTY_EMAIL_KEY: 'customer@example.com',
            rewards.POINTS_KEY: 1000,
        })
        self.add_to_cart()
        html = self.client.get(reverse('shop:cart_detail')).content.decode()
        self.assertIn('max="40"', html)
        self.assertEqual(self.client.session[rewards.POINTS_KEY], 40)

        self.post_checkout()
        order = Order.objects.get(email='customer@example.com')
        self.assertEqual(order.discount, Decimal('2.00'))
        self.assertEqual(order.total, Decimal('8.00'))
        self.assertEqual(order.points_redeemed, 40)

    def test_ajax_update_recalculates_discounted_total(self):
        Coupon.objects.create(code='DIEZ', percent=Decimal('10'))
        self.add_to_cart()
        self.apply_coupon('DIEZ')
        response = self.post(
            reverse('shop:cart_update', args=[self.product.id]),
            {'qty': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        data = response.json()
        self.assertTrue(data['has_coupon'])
        self.assertEqual(data['coupon_discount'], '$2.00 USD')
        self.assertEqual(data['total'], '$18.00 USD')

    def test_failed_stripe_start_restores_benefits(self):
        Coupon.objects.create(code='DIEZ', percent=Decimal('10'))
        LoyaltyAccount.objects.create(
            email='customer@example.com', points=200, lifetime_points=200,
        )
        self.set_session(**{
            rewards.LOYALTY_EMAIL_KEY: 'customer@example.com',
            rewards.POINTS_KEY: 20,
            rewards.COUPON_KEY: 'DIEZ',
        })
        self.add_to_cart(qty=2)
        response = self.post_checkout(ajax=True)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(
            LoyaltyAccount.objects.get(email='customer@example.com').points, 200
        )
        self.assertEqual(Coupon.objects.get().uses, 0)

    def test_receipt_shows_coupon_and_points(self):
        Coupon.objects.create(code='BIENVENIDO', percent=Decimal('10'))
        LoyaltyAccount.objects.create(
            email='customer@example.com', points=200, lifetime_points=200,
        )
        self.set_session(**{
            rewards.LOYALTY_EMAIL_KEY: 'customer@example.com',
            rewards.POINTS_KEY: 20,
            rewards.COUPON_KEY: 'BIENVENIDO',
        })
        self.add_to_cart(qty=2)
        self.post_checkout()
        body = mail.outbox[0].body
        self.assertIn('BIENVENIDO', body)
        self.assertIn('Points used', body)
        self.assertIn('Discount: -$3.00 USD', body)
        self.assertIn('$17.00 USD', body)


@override_settings(
    CJ_API_KEY='test-key', CJ_ACCESS_TOKEN='', CJ_PAY_TYPE=3,
    CJ_DESTINATION_COUNTRY='MX', CJ_STOCK_COUNTRY='MX',
)
class CJTests(ShopTestCase):
    """CJ calls are mocked: no credentials or network are needed."""

    def make_order(self):
        order = Order.objects.create(
            first_name='Ana', last_name='Pérez', email='cj@example.com',
            address='Calle 1', city='CDMX', state='CDMX',
            postal_code='06000', country='Mexico',
            total=Decimal('10.00'), currency='MXN', language='es',
        )
        OrderItem.objects.create(
            order=order, product=self.product, name=self.product.name,
            price=Decimal('10.00'), qty=1,
            supplier='CJ', supplier_sku='CJ-1',
        )
        return order

    def test_disabled_integration_never_calls_cj(self):
        with override_settings(CJ_API_KEY='', CJ_ACCESS_TOKEN=''):
            order = self.make_order()
            self.assertFalse(cj.is_enabled())
            with self.assertRaises(cj.CJError):
                cj.create_order(order)
            self.assertIsNone(cj.submit_for_order(order))
        self.assertFalse(SupplierOrder.objects.filter(order=order).exists())

    def test_create_order_uses_variant_and_is_idempotent(self):
        order = self.make_order()
        calls = []

        def fake_call(method, path, payload=None, params=None):
            calls.append((method, path, payload, params))
            if path == cj.PRODUCT_PATH:
                return {
                    'variants': [{
                        'vid': 'vid-1',
                        'variantSku': 'CJ-1-RED',
                        'inventories': [{
                            'countryCode': 'MX', 'totalInventory': 7,
                        }],
                    }],
                }
            if path == cj.CREATE_ORDER_PATH:
                return {
                    'orderId': 'CJ-123', 'orderNumber': 'PEP-CJ',
                    'actualPayment': '6.50',
                }
            raise AssertionError(f'Unexpected CJ call: {path}')

        with patch.object(cj, '_call', side_effect=fake_call):
            record = cj.create_order(order)
            cj.create_order(order)  # retry must not create a second supplier order

        self.assertEqual(len(calls), 2)  # product lookup + one create order
        self.assertEqual(record.cj_order_id, 'CJ-123')
        self.assertEqual(record.status, SupplierOrder.Status.SUBMITTED)
        self.assertEqual(record.cost_usd, Decimal('6.50'))
        self.assertIsNotNone(record.submitted_at)

        payload = calls[1][2]
        self.assertEqual(payload['payType'], 3)
        self.assertEqual(payload['shippingCountryCode'], 'MX')
        self.assertEqual(str(payload['shopAmount']), '10.00')
        self.assertFalse(payload['isSandbox'])
        line = payload['products'][0]
        self.assertEqual(line['vid'], 'vid-1')
        self.assertEqual(line['sku'], 'CJ-1-RED')
        self.assertEqual(line['quantity'], 1)

        product = Product.objects.get(pk=self.product.pk)
        self.assertEqual(product.supplier_variant_sku, 'CJ-1-RED')
        self.assertEqual(product.supplier_vid, 'vid-1')
        self.assertEqual(product.stock, 7)
        self.assertEqual(SupplierOrder.objects.filter(order=order).count(), 1)

    def test_sync_tracking_ships_once_and_emails_customer(self):
        order = self.make_order()
        record = SupplierOrder.objects.create(
            order=order, order_number='PEP-1', cj_order_id='CJ-123',
            status=SupplierOrder.Status.SUBMITTED,
        )
        mail.outbox.clear()

        def fake_call(method, path, payload=None, params=None):
            if path == cj.ORDER_DETAIL_PATH:
                return {
                    'orderStatus': 'SHIPPED',
                    'trackNumber': 'TRACK-1',
                    'trackingUrl': 'https://track.example/1',
                    'logisticName': 'CJPacket Ordinary',
                    'orderAmount': 6.5,
                }
            if path == cj.TRACK_INFO_PATH:
                return [{
                    'trackingNumber': 'TRACK-1',
                    'trackingStatus': 'In transit',
                    'lastMileCarrier': 'CJPacket',
                }]
            raise AssertionError(f'Unexpected CJ call: {path}')

        with patch.object(cj, '_call', side_effect=fake_call):
            cj.sync_order(record)
            cj.sync_order(record)  # no duplicate shipping email

        order.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPED)
        self.assertEqual(order.points_earned, 10)
        self.assertEqual(record.status, SupplierOrder.Status.SHIPPED)
        self.assertEqual(record.tracking_number, 'TRACK-1')
        self.assertEqual(record.tracking_status, 'In transit')
        self.assertEqual(record.tracking_url, 'https://track.example/1')
        self.assertTrue(record.notified_shipped)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('TRACK-1', mail.outbox[0].body)
        self.assertIn('https://track.example/1', mail.outbox[0].body)

    def test_sync_stock_disables_and_restores_products(self):
        stock = {'value': 0}

        def fake_call(method, path, payload=None, params=None):
            self.assertEqual(path, cj.PRODUCT_PATH)
            return {
                'variants': [{
                    'vid': 'vid-1',
                    'variantSku': 'CJ-1-RED',
                    'inventories': [{
                        'countryCode': 'MX', 'totalInventory': stock['value'],
                    }],
                }],
            }

        queryset = Product.objects.filter(pk=self.product.pk)
        with patch.object(cj, '_call', side_effect=fake_call):
            updated, disabled, errors = cj.sync_products(queryset)
            self.assertEqual((updated, disabled, errors), (1, 1, []))

            product = Product.objects.get(pk=self.product.pk)
            self.assertEqual(product.stock, 0)
            self.assertFalse(product.available)
            self.assertTrue(product.disabled_by_stock)

            stock['value'] = 7
            updated, disabled, errors = cj.sync_products(queryset)
            self.assertEqual((updated, disabled, errors), (1, 0, []))

        product.refresh_from_db()
        self.assertEqual(product.stock, 7)
        self.assertTrue(product.available)
        self.assertFalse(product.disabled_by_stock)
        self.assertIsNotNone(product.stock_checked_at)

