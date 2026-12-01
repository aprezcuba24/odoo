# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command, fields
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'merchant_store')
class TestMerchantStoreMultiCurrency(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        app_data = cls.env['ir.model.data'].sudo().search([
            ('module', '=', 'company_onboarding'),
            ('name', '=', 'optional_app_merchant_store'),
        ], limit=1)
        if app_data and 'optional_app_ids' in cls.company._fields:
            app = cls.env[app_data.model].sudo().browse(app_data.res_id)
            if app.exists() and app not in cls.company.optional_app_ids:
                cls.company.write({'optional_app_ids': [Command.link(app.id)]})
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

        cls.municipality = cls.env['order_bridge.municipality'].create({
            'name': 'Municipio MC',
        })
        cls.neighborhood = cls.env['order_bridge.neighborhood'].create({
            'name': 'Barrio MC',
            'municipality_id': cls.municipality.id,
        })
        cls.partner = cls.env['res.partner'].create({
            'name': 'Cliente Comercios MC',
            'company_id': cls.company.id,
        })
        cls.env['order_bridge.partner_address'].create({
            'partner_id': cls.partner.id,
            'municipality_id': cls.municipality.id,
            'neighborhood_id': cls.neighborhood.id,
            'street': 'Calle 1',
        })
        cls.device_key = f'ms-mc-{uuid.uuid4().hex[:12]}'
        cls.device = cls.env['order_bridge.device'].create({
            'device_key': cls.device_key,
            'partner_id': cls.partner.id,
            'company_id': cls.company.id,
            'phone': '+5352234567',
            'phone_validated': True,
        })

        cls.merchant_a = cls.env['merchant_store.merchant'].create({
            'name': 'Comerciante A MC',
            'company_id': cls.company.id,
        })
        cls.merchant_b = cls.env['merchant_store.merchant'].create({
            'name': 'Comerciante B MC',
            'company_id': cls.company.id,
        })
        cls.env['merchant_store.messaging_price'].create({
            'merchant_id': cls.merchant_a.id,
            'neighborhood_id': cls.neighborhood.id,
            'price': 20.0,
        })

        cls.prod_a_cup = cls.env['product.template'].create({
            'name': 'Arroz Comercio A',
            'type': 'service',
            'list_price': 100.0,
            'taxes_id': [(5, 0, 0)],
            'price_currency_id': cls.cup.id,
            'merchant_id': cls.merchant_a.id,
            'company_id': cls.company.id,
        }).product_variant_id
        cls.prod_a_usd = cls.env['product.template'].create({
            'name': 'Nevera Comercio A',
            'type': 'service',
            'list_price': 300.0,
            'taxes_id': [(5, 0, 0)],
            'price_currency_id': cls.usd.id,
            'merchant_id': cls.merchant_a.id,
            'company_id': cls.company.id,
        }).product_variant_id
        cls.prod_b_cup = cls.env['product.template'].create({
            'name': 'Frijoles Comercio B',
            'type': 'service',
            'list_price': 50.0,
            'taxes_id': [(5, 0, 0)],
            'price_currency_id': cls.cup.id,
            'merchant_id': cls.merchant_b.id,
            'company_id': cls.company.id,
        }).product_variant_id

    def _headers(self):
        return {
            'Authorization': f'Bearer {self.device_key}',
            'Content-Type': 'application/json',
        }

    def test_merchant_offline_mixed_rejected_and_single_currency_split_by_merchant(self):
        # Mixed currencies in one offline checkout -> 400
        res_mixed = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': f'chk-mix-{uuid.uuid4().hex[:8]}',
                'lines': [
                    {'product_id': self.prod_a_cup.id, 'qty': 1},
                    {'product_id': self.prod_a_usd.id, 'qty': 1},
                ],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_mixed.status_code, 400)

        # Single currency (CUP) with two merchants -> two suborders in CUP
        # include_messaging_fee=False skips messaging fee
        res_cup = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': f'chk-cup-{uuid.uuid4().hex[:8]}',
                'include_messaging_fee': False,
                'lines': [
                    {'product_id': self.prod_a_cup.id, 'qty': 1},
                    {'product_id': self.prod_b_cup.id, 'qty': 1},
                ],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_cup.status_code, 200)
        orders = res_cup.json()['orders']
        self.assertEqual(len(orders), 2)
        self.assertEqual({o['currency'] for o in orders}, {'CUP'})
        self.assertEqual({o['messaging_fee'] for o in orders}, {0.0})

        # include_messaging_fee=True freezes fee (default)
        res_fee = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': f'chk-fee-{uuid.uuid4().hex[:8]}',
                'lines': [
                    {'product_id': self.prod_a_usd.id, 'qty': 1},
                ],
            }),
            headers=self._headers(),
        )
        self.assertEqual(res_fee.status_code, 200)
        order_usd = res_fee.json()['orders'][0]
        self.assertEqual(order_usd['currency'], 'USD')
        self.assertEqual(order_usd['amount_total'], 300.0)
        if self.company.currency_id == self.usd:
            self.assertEqual(order_usd['messaging_fee'], 20.0)

    def test_merchant_gateway_converts_mixed_currencies_to_gateway_currency(self):
        self.company.order_bridge_gateway_currency_id = self.usd
        # Ensure CUP rate exists (400 CUP = 1 USD)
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

        purchase_id = f'purch-{uuid.uuid4().hex[:8]}'
        res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': f'chk-gw-{uuid.uuid4().hex[:8]}',
                'payment_method': 'gateway',
                'client_purchase_id': purchase_id,
                'lines': [
                    {'product_id': self.prod_a_cup.id, 'qty': 4},  # 400 CUP -> 1 USD
                    {'product_id': self.prod_a_usd.id, 'qty': 1},  # 300 USD -> 300 USD
                    {'product_id': self.prod_b_cup.id, 'qty': 8},  # 400 CUP -> 1 USD
                ],
            }),
            headers=self._headers(),
        )
        if 'payment_gateway.payment.attempt' not in self.env:
            self.assertEqual(res.status_code, 400)
            return
        self.assertEqual(res.status_code, 200)
        orders = res.json()['orders']
        self.assertEqual(len(orders), 2)
        by_merchant = {o['merchant_id']: o for o in orders}
        self.assertEqual(by_merchant[self.merchant_a.id]['currency'], 'USD')
        self.assertAlmostEqual(by_merchant[self.merchant_a.id]['amount_total'], 301.0, places=2)
        self.assertEqual(by_merchant[self.merchant_b.id]['currency'], 'USD')
        self.assertAlmostEqual(by_merchant[self.merchant_b.id]['amount_total'], 1.0, places=2)
