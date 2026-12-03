# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import fields
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'order_bridge')
class TestOrderBridgeMultiCurrency(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.cup = cls.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', 'CUP')], limit=1
        )
        if not cls.cup:
            cls.cup = cls.env['res.currency'].create({
                'name': 'CUP',
                'symbol': 'CUP',
                'rounding': 0.01,
            })
        cls.cup.active = True

        cls.usd = cls.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', 'USD')], limit=1
        )
        cls.usd.active = True

        cls.partner = cls.env['res.partner'].create({
            'name': 'Cliente Multi Moneda',
            'company_id': cls.company.id,
        })
        cls.device_key = f'mc-dev-{uuid.uuid4().hex[:12]}'
        cls.device = cls.env['order_bridge.device'].create({
            'device_key': cls.device_key,
            'partner_id': cls.partner.id,
            'company_id': cls.company.id,
            'phone': '+5351234567',
            'phone_validated': True,
        })

        cls.rice_tmpl = cls.env['product.template'].create({
            'name': 'Arroz MC',
            'type': 'service',
            'list_price': 10.0,
            'taxes_id': [(5, 0, 0)],
            'price_currency_id': cls.cup.id,
            'order_bridge_visible': True,
            'company_id': cls.company.id,
        })
        cls.rice = cls.rice_tmpl.product_variant_id

        cls.fridge_tmpl = cls.env['product.template'].create({
            'name': 'Refrigerador MC',
            'type': 'service',
            'list_price': 400.0,
            'taxes_id': [(5, 0, 0)],
            'price_currency_id': cls.usd.id,
            'order_bridge_visible': True,
            'company_id': cls.company.id,
        })
        cls.fridge = cls.fridge_tmpl.product_variant_id

        cls.default_tmpl = cls.env['product.template'].create({
            'name': 'Producto Default MC',
            'type': 'service',
            'list_price': 25.0,
            'order_bridge_visible': True,
            'company_id': cls.company.id,
        })
        cls.default_prod = cls.default_tmpl.product_variant_id

    def _headers(self):
        return {
            'Authorization': f'Bearer {self.device_key}',
            'Content-Type': 'application/json',
        }

    def test_catalog_exposes_product_currency_without_converting(self):
        res = self.url_open(
            f'/api/order_bridge/products/{self.rice.id}',
            headers=self._headers(),
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['list_price'], 10.0)
        self.assertEqual(data['currency'], 'CUP')

        res_usd = self.url_open(
            f'/api/order_bridge/products/{self.fridge.id}',
            headers=self._headers(),
        )
        self.assertEqual(res_usd.status_code, 200)
        data_usd = res_usd.json()
        self.assertEqual(data_usd['list_price'], 400.0)
        self.assertEqual(data_usd['currency'], 'USD')

        res_def = self.url_open(
            f'/api/order_bridge/products/{self.default_prod.id}',
            headers=self._headers(),
        )
        self.assertEqual(res_def.status_code, 200)
        self.assertEqual(res_def.json()['currency'], self.company.currency_id.name)

    def test_checkout_currency_endpoint(self):
        self.company.order_bridge_gateway_currency_id = False
        res = self.url_open(
            '/api/order_bridge/checkout-currency',
            headers=self._headers(),
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['company_currency'], self.company.currency_id.name)
        self.assertEqual(data['gateway_currency'], self.company.currency_id.name)
        self.assertEqual(data['factors'][self.company.currency_id.name], 1.0)

        # Configure gateway currency USD and CUP rate (e.g. 400 CUP = 1 USD)
        self.company.order_bridge_gateway_currency_id = self.usd
        if self.company.currency_id == self.usd:
            self.env['res.currency.rate'].create({
                'name': fields.Date.today(),
                'currency_id': self.cup.id,
                'company_id': self.company.id,
                'rate': 400.0,
            })
        else:
            self.env['res.currency.rate'].create({
                'name': fields.Date.today(),
                'currency_id': self.usd.id,
                'company_id': self.company.id,
                'rate': 1.0 / 400.0,
            })
        res2 = self.url_open(
            '/api/order_bridge/checkout-currency',
            headers=self._headers(),
        )
        self.assertEqual(res2.status_code, 200)
        data2 = res2.json()
        self.assertEqual(data2['gateway_currency'], 'USD')
        self.assertEqual(data2['factors']['USD'], 1.0)
        self.assertAlmostEqual(data2['factors']['CUP'], 0.0025, places=6)

    def test_offline_rejects_mixed_currencies_and_accepts_separate_calls(self):
        before_count = self.env['sale.order'].search_count([])
        mixed_res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': f'mixed-{uuid.uuid4().hex[:8]}',
                'lines': [
                    {'product_id': self.rice.id, 'qty': 1},
                    {'product_id': self.fridge.id, 'qty': 1},
                ],
            }),
            headers=self._headers(),
        )
        self.assertEqual(mixed_res.status_code, 400)
        self.assertEqual(self.env['sale.order'].search_count([]), before_count)

        res_cup = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': f'cup-{uuid.uuid4().hex[:8]}',
                'lines': [{'product_id': self.rice.id, 'qty': 1}],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_cup.status_code, 200)
        cup_data = res_cup.json()
        self.assertEqual(cup_data['currency'], 'CUP')
        self.assertEqual(cup_data['amount_total'], 10.0)

        res_usd = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': f'usd-{uuid.uuid4().hex[:8]}',
                'lines': [{'product_id': self.fridge.id, 'qty': 1}],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_usd.status_code, 200)
        usd_data = res_usd.json()
        self.assertEqual(usd_data['currency'], 'USD')
        self.assertEqual(usd_data['amount_total'], 400.0)
