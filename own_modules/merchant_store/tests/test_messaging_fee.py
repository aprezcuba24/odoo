# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests.common import HttpCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestMerchantStoreMessagingFee(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('es_ES')
        Company = cls.env['res.company']
        cls.company_a = Company.create({
            'name': 'Messaging Co A',
            'order_bridge_slug': 'messaging-co-a',
        })
        cls.company_b = Company.create({
            'name': 'Messaging Co B',
            'order_bridge_slug': 'messaging-co-b',
        })
        cls._enable_merchant_store_app(cls.company_a)
        cls._enable_merchant_store_app(cls.company_b)

        cls.municipality = cls.env['order_bridge.municipality'].sudo().create({
            'name': 'Municipio Mensajería Test',
            'company_id': cls.company_a.id,
        })
        cls.neighborhood_1 = cls.env['order_bridge.neighborhood'].sudo().create({
            'name': 'Barrio Tarifa 1',
            'municipality_id': cls.municipality.id,
        })
        cls.neighborhood_2 = cls.env['order_bridge.neighborhood'].sudo().create({
            'name': 'Barrio Tarifa 2',
            'municipality_id': cls.municipality.id,
        })
        cls.neighborhood_archived = cls.env['order_bridge.neighborhood'].sudo().create({
            'name': 'Barrio Archivado',
            'municipality_id': cls.municipality.id,
            'active': False,
        })

        Merchant = cls.env['merchant_store.merchant']
        cls.merchant_a1 = Merchant.create({
            'name': 'Comercio A1',
            'company_id': cls.company_a.id,
        })
        cls.merchant_a2 = Merchant.create({
            'name': 'Comercio A2',
            'company_id': cls.company_a.id,
        })
        cls.merchant_a_archived = Merchant.create({
            'name': 'Comercio Archivado',
            'company_id': cls.company_a.id,
            'active': False,
        })
        cls.merchant_b = Merchant.create({
            'name': 'Comercio B',
            'company_id': cls.company_b.id,
        })

        ProductTemplate = cls.env['product.template']
        cls.product_a1 = ProductTemplate.with_company(cls.company_a).create({
            'name': 'Producto A1',
            'list_price': 100.0,
            'merchant_id': cls.merchant_a1.id,
            'sale_ok': True,
        })
        cls.product_a2 = ProductTemplate.with_company(cls.company_a).create({
            'name': 'Producto A2',
            'list_price': 50.0,
            'merchant_id': cls.merchant_a2.id,
            'sale_ok': True,
        })

    @classmethod
    def _enable_merchant_store_app(cls, company):
        optional = cls.env['ir.model.data'].sudo().search([
            ('module', '=', 'company_onboarding'),
            ('name', '=', 'optional_app_merchant_store'),
        ], limit=1)
        if not optional:
            return
        app = cls.env['company.optional.app'].browse(optional.res_id)
        if app.exists() and app not in company.optional_app_ids:
            company.write({'optional_app_ids': [Command.link(app.id)]})

    def _register_device(self, company, phone=None):
        key = str(uuid.uuid4())
        phone = phone or f'6{uuid.uuid4().int % 10_000_000:07d}'
        resp = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({
                'phone': phone,
                'device_key': key,
                'company_slug': company.order_bridge_slug,
            }),
            headers={'Content-Type': 'application/json'},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        device = self.env['order_bridge.device'].sudo().search(
            [('company_id', '=', company.id)], order='id desc', limit=1
        )
        return key, device.partner_id

    def _set_partner_address(self, partner, neighborhood):
        Address = self.env['order_bridge.partner_address'].sudo()
        existing = Address.search([('partner_id', '=', partner.id)], limit=1)
        vals = {
            'street': 'Calle 10 #20',
            'municipality_id': neighborhood.municipality_id.id,
            'neighborhood_id': neighborhood.id,
            'state': 'La Habana',
        }
        if existing:
            existing.write(vals)
        else:
            Address.create({'partner_id': partner.id, **vals})

    def _headers(self, api_key):
        return {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        }

    def test_tariff_unique_and_non_negative(self):
        Price = self.env['merchant_store.messaging_price']
        Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 250.0,
        })
        with self.assertRaises(ValidationError):
            Price.create({
                'merchant_id': self.merchant_a1.id,
                'neighborhood_id': self.neighborhood_2.id,
                'price': -10.0,
            })
        with mute_logger('odoo.sql_db'):
            with self.env.cr.savepoint():
                with self.assertRaises(IntegrityError):
                    Price.create({
                        'merchant_id': self.merchant_a1.id,
                        'neighborhood_id': self.neighborhood_1.id,
                        'price': 300.0,
                    })

    def test_checkout_freezes_fee_per_merchant_and_idempotency(self):
        Price = self.env['merchant_store.messaging_price'].sudo()
        p1 = Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 300.0,
        })
        Price.create({
            'merchant_id': self.merchant_a2.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 150.0,
        })

        partner = self.env['res.partner'].create({
            'name': 'Cliente Tarifa',
            'company_id': self.company_a.id,
        })
        self._set_partner_address(partner, self.neighborhood_1)

        checkout_id = f'chk-{uuid.uuid4().hex[:8]}'
        orders = self.env['sale.order'].merchant_store_checkout(
            self.company_a,
            partner,
            checkout_id,
            [
                {'product_id': self.product_a1.product_variant_id.id, 'qty': 2},
                {'product_id': self.product_a2.product_variant_id.id, 'qty': 1},
            ],
        )
        by_merchant = {o.merchant_id.id: o for o in orders}
        o1 = by_merchant[self.merchant_a1.id]
        o2 = by_merchant[self.merchant_a2.id]
        self.assertEqual(o1.messaging_fee, 300.0)
        self.assertEqual(o2.messaging_fee, 150.0)
        # amount_total only includes products, not messaging_fee
        self.assertEqual(o1.amount_total, 200.0)
        self.assertEqual(o2.amount_total, 50.0)
        self.assertEqual(o1.amount_total_with_messaging, 500.0)
        self.assertEqual(o2.amount_total_with_messaging, 200.0)

        # Updating tariff later does not change existing order or idempotent retry
        p1.write({'price': 999.0})
        self.assertEqual(o1.messaging_fee, 300.0)
        retry = self.env['sale.order'].merchant_store_checkout(
            self.company_a,
            partner,
            checkout_id,
            [
                {'product_id': self.product_a1.product_variant_id.id, 'qty': 2},
                {'product_id': self.product_a2.product_variant_id.id, 'qty': 1},
            ],
        )
        self.assertEqual(set(retry.ids), set(orders.ids))
        self.assertEqual(o1.messaging_fee, 300.0)

        # Replacing customer address updates messaging_fee to new neighborhood tariff
        Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_2.id,
            'price': 450.0,
        })
        self._set_partner_address(partner, self.neighborhood_2)
        o1.action_order_bridge_replace_with_customer_address()
        self.assertEqual(o1.messaging_fee, 450.0)

    def test_checkout_without_address_or_without_tariff_sets_zero(self):
        self.env['merchant_store.messaging_price'].sudo().create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 200.0,
        })
        partner_no_addr = self.env['res.partner'].create({
            'name': 'Cliente Sin Dir',
            'company_id': self.company_a.id,
        })
        o_no_addr = self.env['sale.order'].merchant_store_checkout(
            self.company_a,
            partner_no_addr,
            f'chk-noaddr-{uuid.uuid4().hex[:6]}',
            [{'product_id': self.product_a1.product_variant_id.id, 'qty': 1}],
        )
        self.assertEqual(o_no_addr.messaging_fee, 0.0)

        partner_other_nbh = self.env['res.partner'].create({
            'name': 'Cliente Otro Barrio',
            'company_id': self.company_a.id,
        })
        self._set_partner_address(partner_other_nbh, self.neighborhood_2)
        o_other = self.env['sale.order'].merchant_store_checkout(
            self.company_a,
            partner_other_nbh,
            f'chk-other-{uuid.uuid4().hex[:6]}',
            [{'product_id': self.product_a1.product_variant_id.id, 'qty': 1}],
        )
        self.assertEqual(o_other.messaging_fee, 0.0)

    def test_api_messaging_prices_and_order_summary(self):
        Price = self.env['merchant_store.messaging_price'].sudo()
        Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 350.0,
        })
        Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_archived.id,
            'price': 120.0,
        })

        api_key_a, partner_a = self._register_device(self.company_a)
        headers_a = self._headers(api_key_a)

        # Missing neighborhood_id -> 400
        resp_missing = self.url_open('/api/merchant_store/messaging-prices', headers=headers_a)
        self.assertEqual(resp_missing.status_code, 400)

        # Unknown neighborhood_id -> 404
        resp_unknown = self.url_open(
            '/api/merchant_store/messaging-prices?neighborhood_id=99999999',
            headers=headers_a,
        )
        self.assertEqual(resp_unknown.status_code, 404)

        mun_b = self.env['order_bridge.municipality'].sudo().create({
            'name': 'Municipio Mensajería B',
            'company_id': self.company_b.id,
        })
        nbh_b = self.env['order_bridge.neighborhood'].sudo().create({
            'name': 'Barrio Tarifa B',
            'municipality_id': mun_b.id,
        })
        resp_other_nbh = self.url_open(
            f'/api/merchant_store/messaging-prices?neighborhood_id={nbh_b.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_other_nbh.status_code, 404)

        # List all active merchants of company A for neighborhood_1
        resp_list = self.url_open(
            f'/api/merchant_store/messaging-prices?neighborhood_id={self.neighborhood_1.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_list.status_code, 200, resp_list.text)
        body_list = resp_list.json()
        self.assertEqual(body_list['neighborhood_id'], self.neighborhood_1.id)
        by_id = {row['merchant_id']: row['amount'] for row in body_list['items']}
        self.assertEqual(by_id[self.merchant_a1.id], 350.0)
        self.assertEqual(by_id[self.merchant_a2.id], 0.0)
        self.assertNotIn(self.merchant_a_archived.id, by_id)
        self.assertNotIn(self.merchant_b.id, by_id)

        # Single merchant endpoint: configured, unconfigured (0), archived (404), other company (404)
        resp_one = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a1.id}/messaging-price'
            f'?neighborhood_id={self.neighborhood_1.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_one.status_code, 200, resp_one.text)
        self.assertEqual(resp_one.json()['amount'], 350.0)

        resp_zero = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a2.id}/messaging-price'
            f'?neighborhood_id={self.neighborhood_1.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_zero.status_code, 200, resp_zero.text)
        self.assertEqual(resp_zero.json()['amount'], 0.0)

        # Archived neighborhood still quotes if id exists
        resp_arch_nbh = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a1.id}/messaging-price'
            f'?neighborhood_id={self.neighborhood_archived.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_arch_nbh.status_code, 200, resp_arch_nbh.text)
        self.assertEqual(resp_arch_nbh.json()['amount'], 120.0)

        resp_arch_merchant = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a_archived.id}/messaging-price'
            f'?neighborhood_id={self.neighborhood_1.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_arch_merchant.status_code, 404)

        resp_other_co = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_b.id}/messaging-price'
            f'?neighborhood_id={self.neighborhood_1.id}',
            headers=headers_a,
        )
        self.assertEqual(resp_other_co.status_code, 404)

        # Checkout via API returns messaging_fee in order summary
        self._set_partner_address(partner_a, self.neighborhood_1)
        resp_chk = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': f'api-chk-{uuid.uuid4().hex[:8]}',
                'lines': [{'product_id': self.product_a1.product_variant_id.id, 'qty': 1}],
            }),
            headers=headers_a,
        )
        self.assertEqual(resp_chk.status_code, 200, resp_chk.text)
        orders_data = resp_chk.json()['orders']
        self.assertEqual(len(orders_data), 1)
        self.assertEqual(orders_data[0]['messaging_fee'], 350.0)
        self.assertFalse(orders_data[0]['messaging_fee_negotiable'])
        self.assertEqual(orders_data[0]['amount_total'], 100.0)

    def test_negotiable_tariff_checkout_and_manual_fee(self):
        Price = self.env['merchant_store.messaging_price'].sudo()
        tariff = Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 275.0,
            'negotiable': True,
        })
        self.assertEqual(tariff.price, 0.0)
        self.assertTrue(tariff.negotiable)

        partner = self.env['res.partner'].create({
            'name': 'Cliente Negocia Envío',
            'company_id': self.company_a.id,
        })
        self._set_partner_address(partner, self.neighborhood_1)

        orders = self.env['sale.order'].merchant_store_checkout(
            self.company_a,
            partner,
            f'chk-nego-{uuid.uuid4().hex[:8]}',
            [{'product_id': self.product_a1.product_variant_id.id, 'qty': 1}],
        )
        order = orders[0]
        self.assertEqual(order.messaging_fee, 0.0)
        self.assertTrue(order.messaging_fee_negotiable)
        self.assertEqual(order.amount_total, 100.0)
        self.assertEqual(order.amount_total_with_messaging, 100.0)

        order.write({'messaging_fee': 80.0})
        self.assertEqual(order.messaging_fee, 80.0)
        self.assertEqual(order.amount_total_with_messaging, 180.0)

        fixed = Price.create({
            'merchant_id': self.merchant_a2.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 40.0,
        })
        self.assertFalse(fixed.negotiable)
        partner_fixed = self.env['res.partner'].create({
            'name': 'Cliente Tarifa Fija',
            'company_id': self.company_a.id,
        })
        self._set_partner_address(partner_fixed, self.neighborhood_1)
        fixed_order = self.env['sale.order'].merchant_store_checkout(
            self.company_a,
            partner_fixed,
            f'chk-fixed-{uuid.uuid4().hex[:8]}',
            [{'product_id': self.product_a2.product_variant_id.id, 'qty': 1}],
        )[0]
        self.assertEqual(fixed_order.messaging_fee, 40.0)
        self.assertFalse(fixed_order.messaging_fee_negotiable)
        with self.assertRaises(ValidationError):
            fixed_order.write({'messaging_fee': 99.0})

    def test_api_messaging_prices_negotiable_flag(self):
        Price = self.env['merchant_store.messaging_price'].sudo()
        Price.create({
            'merchant_id': self.merchant_a1.id,
            'neighborhood_id': self.neighborhood_1.id,
            'negotiable': True,
            'price': 10.0,
        })
        Price.create({
            'merchant_id': self.merchant_a2.id,
            'neighborhood_id': self.neighborhood_1.id,
            'price': 55.0,
        })

        api_key, partner = self._register_device(self.company_a)
        headers = self._headers(api_key)
        self._set_partner_address(partner, self.neighborhood_1)

        resp_list = self.url_open(
            f'/api/merchant_store/messaging-prices?neighborhood_id={self.neighborhood_1.id}',
            headers=headers,
        )
        self.assertEqual(resp_list.status_code, 200, resp_list.text)
        by_id = {row['merchant_id']: row for row in resp_list.json()['items']}
        self.assertEqual(by_id[self.merchant_a1.id]['amount'], 0.0)
        self.assertTrue(by_id[self.merchant_a1.id]['negotiable'])
        self.assertEqual(by_id[self.merchant_a2.id]['amount'], 55.0)
        self.assertFalse(by_id[self.merchant_a2.id]['negotiable'])

        resp_one = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a1.id}/messaging-price'
            f'?neighborhood_id={self.neighborhood_1.id}',
            headers=headers,
        )
        self.assertEqual(resp_one.status_code, 200, resp_one.text)
        body = resp_one.json()
        self.assertEqual(body['amount'], 0.0)
        self.assertTrue(body['negotiable'])

        resp_chk = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': f'api-nego-{uuid.uuid4().hex[:8]}',
                'lines': [{'product_id': self.product_a1.product_variant_id.id, 'qty': 1}],
            }),
            headers=headers,
        )
        self.assertEqual(resp_chk.status_code, 200, resp_chk.text)
        order_data = resp_chk.json()['orders'][0]
        self.assertEqual(order_data['messaging_fee'], 0.0)
        self.assertTrue(order_data['messaging_fee_negotiable'])
