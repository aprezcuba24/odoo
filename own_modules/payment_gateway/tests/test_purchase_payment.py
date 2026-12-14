# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
from unittest.mock import patch

from odoo.tests import HttpCase, tagged

from odoo.addons.payment_gateway.providers.base import PaymentEvent, PaymentStart


class _FakeStripeProvider:
    def charge_currency(self, code):
        return (code or 'usd').lower()

    def client_config(self):
        return {'publishable_key': 'pk_test_purchase'}

    def start_payment(self, *, amount, currency, reference, order_id):
        return PaymentStart(
            external_id=f'pi_purchase_{reference}',
            sdk_payload={'client_secret': f'pi_purchase_{reference}_secret'},
        )


@tagged('post_install', '-at_install', 'payment_gateway')
class TestPurchasePayment(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.usd = cls.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', 'USD')], limit=1
        )
        cls.usd.active = True
        cls.company.order_bridge_gateway_currency_id = cls.usd

        cls.partner = cls.env['res.partner'].create({
            'name': 'Cliente Purchase Stripe',
            'company_id': cls.company.id,
        })
        cls.device_key = f'pg-purch-{uuid.uuid4().hex[:12]}'
        cls.device = cls.env['order_bridge.device'].create({
            'device_key': cls.device_key,
            'partner_id': cls.partner.id,
            'company_id': cls.company.id,
            'phone': '+5353234567',
            'phone_validated': True,
        })
        cls.store_prod = cls.env['product.template'].create({
            'name': 'Producto Tienda PG',
            'type': 'service',
            'list_price': 50.0,
            'taxes_id': [(5, 0, 0)],
            'price_currency_id': cls.usd.id,
            'order_bridge_visible': True,
            'company_id': cls.company.id,
        }).product_variant_id

    def _headers(self):
        return {
            'Authorization': f'Bearer {self.device_key}',
            'Content-Type': 'application/json',
        }

    def test_purchase_single_payment_intent_and_webhook_distribution(self):
        purchase_id = f'purch-{uuid.uuid4().hex[:10]}'
        res_order = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': f'ord-{uuid.uuid4().hex[:8]}',
                'payment_method': 'gateway',
                'client_purchase_id': purchase_id,
                'lines': [{'product_id': self.store_prod.id, 'qty': 1}],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_order.status_code, 200)
        order_1 = self.env['sale.order'].browse(res_order.json()['id'])
        # Leave reviewing so the next POST creates a second order for the same purchase.
        order_1.action_order_bridge_negotiate()

        # Second order in the same purchase
        res_order_2 = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': f'ord2-{uuid.uuid4().hex[:8]}',
                'payment_method': 'gateway',
                'client_purchase_id': purchase_id,
                'lines': [{'product_id': self.store_prod.id, 'qty': 2}],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_order_2.status_code, 200)
        order_2 = self.env['sale.order'].browse(res_order_2.json()['id'])
        self.assertNotEqual(order_2.id, order_1.id)

        fake_provider = _FakeStripeProvider()
        with patch(
            'odoo.addons.payment_gateway.services.orchestrator.PaymentOrchestrator.provider',
            return_value=fake_provider,
        ):
            # Per-order endpoint must reject orders belonging to a purchase
            res_single = self.url_open(
                f'/api/order_bridge/orders/{order_1.id}/payments/stripe',
                data=b'{}',
                headers=self._headers(),
            )
            self.assertEqual(res_single.status_code, 400)

            # Purchase endpoint opens one PaymentIntent for 50 + 100 = 150 USD
            res_purch = self.url_open(
                f'/api/order_bridge/purchases/{purchase_id}/payments/stripe',
                data=b'{}',
                headers=self._headers(),
            )
            self.assertEqual(res_purch.status_code, 200)
            payload = res_purch.json()
            self.assertEqual(payload['amount'], 150.0)
            self.assertEqual(payload['currency'], 'usd')

            # Webhook succeeded distributes one payment line per order
            from odoo.addons.payment_gateway.services.orchestrator import PaymentOrchestrator

            orchestrator = PaymentOrchestrator(env=self.env)
            orchestrator.apply_webhook_event(
                PaymentEvent(
                    external_id=payload['external_id'],
                    status='succeeded',
                    amount=150.0,
                ),
                company=self.company,
            )

        order_1.invalidate_recordset()
        order_2.invalidate_recordset()
        self.assertEqual(order_1.order_bridge_amount_paid, 50.0)
        self.assertEqual(order_1.order_bridge_amount_due, 0.0)
        self.assertEqual(order_2.order_bridge_amount_paid, 100.0)
        self.assertEqual(order_2.order_bridge_amount_due, 0.0)
