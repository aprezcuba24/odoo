# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged

from odoo.addons.order_bridge.schemas.responses import (
    OrderCreatedResponse,
    SaleOrderDetailResponse,
    SaleOrderSummary,
)
from odoo.addons.order_bridge.utils.constant import API_LANG


@tagged('post_install', '-at_install')
class TestMerchantStoreApi(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('es_ES')
        Company = cls.env['res.company']
        cls.company_a = Company.create({
            'name': 'Merchant API Co A',
            'order_bridge_slug': 'merchant-api-co-a',
        })
        cls.company_b = Company.create({
            'name': 'Merchant API Co B',
            'order_bridge_slug': 'merchant-api-co-b',
        })
        cls._enable_merchant_store_app(cls.company_a)
        cls._enable_merchant_store_app(cls.company_b)

        Merchant = cls.env['merchant_store.merchant']
        cls.merchant_a = Merchant.create({
            'name': 'API Merchant A',
            'company_id': cls.company_a.id,
        })
        cls.merchant_a2 = Merchant.create({
            'name': 'API Merchant A2',
            'company_id': cls.company_a.id,
        })
        cls.merchant_a_archived = Merchant.create({
            'name': 'API Merchant Archived',
            'company_id': cls.company_a.id,
            'active': False,
        })
        cls.merchant_b = Merchant.create({
            'name': 'API Merchant B',
            'company_id': cls.company_b.id,
        })

        ProductTemplate = cls.env['product.template']
        cls.uom_dozen = cls.env.ref('uom.product_uom_dozen')
        cls.product_a = ProductTemplate.with_company(cls.company_a).create({
            'name': 'API producto A',
            'list_price': 20.0,
            'merchant_id': cls.merchant_a.id,
            'sale_ok': True,
            'uom_id': cls.uom_dozen.id,
            'description_sale': 'Descripción API producto A',
        })
        cls.product_a2 = ProductTemplate.with_company(cls.company_a).create({
            'name': 'API producto A2',
            'list_price': 15.0,
            'merchant_id': cls.merchant_a2.id,
            'sale_ok': True,
        })
        cls.product_archived_merchant = ProductTemplate.with_company(cls.company_a).create({
            'name': 'API producto archivado',
            'list_price': 8.0,
            'merchant_id': cls.merchant_a_archived.id,
            'sale_ok': True,
        })
        cls.product_b = ProductTemplate.with_company(cls.company_b).create({
            'name': 'API producto B',
            'list_price': 12.0,
            'merchant_id': cls.merchant_b.id,
            'sale_ok': True,
        })
        cls.own_product_a = ProductTemplate.with_company(cls.company_a).create({
            'name': 'API producto propio',
            'list_price': 10.0,
            'company_id': cls.company_a.id,
            'sale_ok': True,
            'order_bridge_visible': True,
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
        payload = {
            'phone': phone,
            'device_key': key,
            'company_slug': company.order_bridge_slug,
        }
        res = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps(payload),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        device = self.env['order_bridge.device'].search([('device_key', '=', key)], limit=1)
        self.assertTrue(device)
        self.assertEqual(device.company_id, company)
        return key, device

    def _auth_headers(self, key, content_type=False):
        headers = {'Authorization': f'Bearer {key}'}
        if content_type:
            headers['Content-Type'] = 'application/json'
        return headers

    def test_public_merchant_logo_other_company_returns_real_image(self):
        png_b64 = (
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        self.merchant_a.logo = png_b64
        self.merchant_a_archived.logo = png_b64
        logo_res = self.url_open(
            f'/web/image/merchant_store.merchant/{self.merchant_a.id}/logo/128x128',
            timeout=60,
        )
        self.assertEqual(logo_res.status_code, 200, logo_res.text)
        self.assertIn('image', (logo_res.headers.get('Content-Type') or '').lower())
        disposition = logo_res.headers.get('Content-Disposition') or ''
        self.assertNotIn('placeholder.png', disposition)

        archived_res = self.url_open(
            f'/web/image/merchant_store.merchant/{self.merchant_a_archived.id}/logo/128x128',
            timeout=60,
        )
        self.assertEqual(archived_res.status_code, 200, archived_res.text)
        archived_disposition = archived_res.headers.get('Content-Disposition') or ''
        self.assertIn('placeholder.png', archived_disposition)

    def test_catalog_public_without_device_key(self):
        headers_a = {'X-Company-Slug': self.company_a.order_bridge_slug}
        headers_b = {'X-Company-Slug': self.company_b.order_bridge_slug}

        res_merchants = self.url_open(
            '/api/merchant_store/merchants',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_merchants.status_code, 200, res_merchants.text)
        names = {item['name'] for item in json.loads(res_merchants.text)['items']}
        self.assertIn('API Merchant A', names)
        self.assertIn('API Merchant A2', names)
        self.assertNotIn('API Merchant Archived', names)
        self.assertNotIn('API Merchant B', names)

        res_other = self.url_open(
            '/api/merchant_store/merchants',
            headers=headers_b,
            timeout=60,
        )
        self.assertEqual(res_other.status_code, 200, res_other.text)
        self.assertEqual(
            {item['name'] for item in json.loads(res_other.text)['items']},
            {'API Merchant B'},
        )

        res_detail = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a.id}',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_detail.status_code, 200, res_detail.text)
        self.assertEqual(json.loads(res_detail.text)['id'], self.merchant_a.id)

        res_products = self.url_open(
            '/api/merchant_store/products',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_products.status_code, 200, res_products.text)
        product_ids = {item['id'] for item in json.loads(res_products.text)['items']}
        self.assertIn(self.product_a.product_variant_id.id, product_ids)
        self.assertIn(self.product_a2.product_variant_id.id, product_ids)
        self.assertNotIn(self.product_archived_merchant.product_variant_id.id, product_ids)
        self.assertNotIn(self.product_b.product_variant_id.id, product_ids)
        self.assertNotIn(self.own_product_a.product_variant_id.id, product_ids)

        res_product_detail = self.url_open(
            f'/api/merchant_store/products/{self.product_a.product_variant_id.id}',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_product_detail.status_code, 200, res_product_detail.text)
        product_detail = json.loads(res_product_detail.text)
        self.assertEqual(product_detail['id'], self.product_a.product_variant_id.id)
        self.assertEqual(
            product_detail['uom_name'],
            self.uom_dozen.with_context(lang=API_LANG).name,
        )
        self.assertEqual(product_detail['description_sale'], 'Descripción API producto A')

    def test_checkout_orders_purchases_require_bearer(self):
        res_checkout = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'lines': [
                    {'product_id': self.product_a.product_variant_id.id, 'qty': 1},
                ],
            }),
            headers={'Content-Type': 'application/json'},
            timeout=60,
            method='POST',
        )
        self.assertEqual(res_checkout.status_code, 401, res_checkout.text)

        res_orders = self.url_open('/api/merchant_store/orders', timeout=60)
        self.assertEqual(res_orders.status_code, 401, res_orders.text)

        res_purchases = self.url_open('/api/merchant_store/purchases', timeout=60)
        self.assertEqual(res_purchases.status_code, 401, res_purchases.text)

    def test_merchants_company_isolation_and_active_only(self):
        key_a, _device_a = self._register_device(self.company_a)
        key_b, _device_b = self._register_device(self.company_b)

        res_a = self.url_open(
            '/api/merchant_store/merchants',
            headers=self._auth_headers(key_a),
            timeout=60,
        )
        self.assertEqual(res_a.status_code, 200, res_a.text)
        data_a = json.loads(res_a.text)
        names_a = {item['name'] for item in data_a['items']}
        self.assertIn('API Merchant A', names_a)
        self.assertIn('API Merchant A2', names_a)
        self.assertNotIn('API Merchant Archived', names_a)
        self.assertNotIn('API Merchant B', names_a)

        res_b = self.url_open(
            '/api/merchant_store/merchants',
            headers=self._auth_headers(key_b),
            timeout=60,
        )
        self.assertEqual(res_b.status_code, 200, res_b.text)
        names_b = {item['name'] for item in json.loads(res_b.text)['items']}
        self.assertEqual(names_b, {'API Merchant B'})

    def test_merchant_detail_own_archived_and_other_company(self):
        key_a, _device_a = self._register_device(self.company_a)
        headers_a = self._auth_headers(key_a)

        res_ok = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a.id}',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_ok.status_code, 200, res_ok.text)
        payload = json.loads(res_ok.text)
        self.assertEqual(payload['id'], self.merchant_a.id)
        self.assertEqual(payload['name'], 'API Merchant A')

        res_archived = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_a_archived.id}',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_archived.status_code, 404, res_archived.text)

        res_other = self.url_open(
            f'/api/merchant_store/merchants/{self.merchant_b.id}',
            headers=headers_a,
            timeout=60,
        )
        self.assertEqual(res_other.status_code, 404, res_other.text)

    def test_products_exclude_archived_merchant_and_other_company(self):
        key_a, _device = self._register_device(self.company_a)
        res = self.url_open(
            '/api/merchant_store/products',
            headers=self._auth_headers(key_a),
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        items = json.loads(res.text)['items']
        ids = {item['id'] for item in items}
        self.assertIn(self.product_a.product_variant_id.id, ids)
        self.assertIn(self.product_a2.product_variant_id.id, ids)
        self.assertNotIn(self.product_archived_merchant.product_variant_id.id, ids)
        self.assertNotIn(self.product_b.product_variant_id.id, ids)
        self.assertNotIn(self.own_product_a.product_variant_id.id, ids)

        res_detail = self.url_open(
            f'/api/merchant_store/products/{self.product_archived_merchant.product_variant_id.id}',
            headers=self._auth_headers(key_a),
            timeout=60,
        )
        self.assertEqual(res_detail.status_code, 404, res_detail.text)

    def test_checkout_splits_idempotent_and_rejects_bad_lines(self):
        key_a, device_a = self._register_device(self.company_a)
        auth = self._auth_headers(key_a, content_type=True)
        payload = {
            'client_checkout_id': str(uuid.uuid4()),
            'lines': [
                {'product_id': self.product_a.product_variant_id.id, 'qty': 2},
                {'product_id': self.product_a2.product_variant_id.id, 'qty': 1},
            ],
        }
        res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps(payload),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data['client_checkout_id'], payload['client_checkout_id'])
        self.assertEqual(len(data['orders']), 2)
        for order in data['orders']:
            self.assertEqual(order['store_state'], 'reviewing')
            self.assertEqual(order['state'], 'draft')
            self.assertTrue(order['merchant_id'])
            self.assertFalse(order['digital_payment'])

        res2 = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                **payload,
                'lines': [
                    {'product_id': self.product_a.product_variant_id.id, 'qty': 99},
                ],
            }),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(res2.status_code, 200, res2.text)
        data2 = json.loads(res2.text)
        self.assertEqual(
            {o['id'] for o in data['orders']},
            {o['id'] for o in data2['orders']},
        )

        bad_own = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'lines': [
                    {'product_id': self.own_product_a.product_variant_id.id, 'qty': 1},
                ],
            }),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(bad_own.status_code, 400, bad_own.text)

        bad_other = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'lines': [
                    {'product_id': self.product_b.product_variant_id.id, 'qty': 1},
                ],
            }),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(bad_other.status_code, 400, bad_other.text)

        bad_archived = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'lines': [
                    {
                        'product_id': self.product_archived_merchant.product_variant_id.id,
                        'qty': 1,
                    },
                ],
            }),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(bad_archived.status_code, 400, bad_archived.text)

        key_b, _device_b = self._register_device(self.company_b)
        stolen = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps(payload),
            headers=self._auth_headers(key_b, content_type=True),
            timeout=60,
        )
        # Same checkout id in another company is a different unique key; must not see A's lines.
        # Buying A's products from B fails with 400.
        self.assertEqual(stolen.status_code, 400, stolen.text)
        self.assertTrue(device_a)

    def test_checkout_digital_payment_marks_all_orders(self):
        key_a, _device_a = self._register_device(self.company_a)
        auth = self._auth_headers(key_a, content_type=True)
        payload = {
            'client_checkout_id': str(uuid.uuid4()),
            'digital_payment': True,
            'lines': [
                {'product_id': self.product_a.product_variant_id.id, 'qty': 1},
                {'product_id': self.product_a2.product_variant_id.id, 'qty': 1},
            ],
        }
        res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps(payload),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(len(data['orders']), 2)
        for order in data['orders']:
            self.assertTrue(order['digital_payment'])
        Order = self.env['sale.order'].sudo()
        created = Order.browse([o['id'] for o in data['orders']])
        self.assertTrue(all(created.mapped('order_bridge_digital_payment')))

    def test_orders_detail_and_archived_merchant_still_listed(self):
        key_a, device_a = self._register_device(self.company_a)
        auth = self._auth_headers(key_a, content_type=True)
        checkout_id = str(uuid.uuid4())
        res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': checkout_id,
                'lines': [
                    {'product_id': self.product_a.product_variant_id.id, 'qty': 1},
                ],
            }),
            headers=auth,
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        order_id = json.loads(res.text)['orders'][0]['id']

        self.merchant_a.active = False

        list_res = self.url_open(
            '/api/merchant_store/orders',
            headers=self._auth_headers(key_a),
            timeout=60,
        )
        self.assertEqual(list_res.status_code, 200, list_res.text)
        ids = {item['id'] for item in json.loads(list_res.text)['items']}
        self.assertIn(order_id, ids)

        detail = self.url_open(
            f'/api/merchant_store/orders/{order_id}',
            headers=self._auth_headers(key_a),
            timeout=60,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        body = json.loads(detail.text)
        self.assertEqual(body['store_state'], 'reviewing')
        self.assertEqual(body['merchant_id'], self.merchant_a.id)
        self.assertEqual(body['merchant_name'], self.merchant_a.name)

        key_other, _ = self._register_device(self.company_a, phone='60999888')
        foreign = self.url_open(
            f'/api/merchant_store/orders/{order_id}',
            headers=self._auth_headers(key_other),
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        apk = self.env['sale.order'].with_company(self.company_a).create({
            'partner_id': device_a.partner_id.id,
            'company_id': self.company_a.id,
            'order_bridge_origin': 'app',
            'order_line': [Command.create({
                'product_id': self.own_product_a.product_variant_id.id,
                'product_uom_qty': 1.0,
            })],
        })
        no_merchant = self.url_open(
            f'/api/merchant_store/orders/{apk.id}',
            headers=self._auth_headers(key_a),
            timeout=60,
        )
        self.assertEqual(no_merchant.status_code, 404, no_merchant.text)

    def test_optional_app_disabled_returns_404(self):
        optional = self.env['ir.model.data'].sudo().search([
            ('module', '=', 'company_onboarding'),
            ('name', '=', 'optional_app_merchant_store'),
        ], limit=1)
        if not optional:
            self.skipTest('company_onboarding not installed')
        app = self.env['company.optional.app'].browse(optional.res_id)
        company = self.env['res.company'].create({
            'name': 'Merchant API Co Off',
            'order_bridge_slug': 'merchant-api-co-off',
        })
        if app in company.optional_app_ids:
            company.write({'optional_app_ids': [Command.unlink(app.id)]})
        self.assertFalse(company.has_optional_app('merchant_store'))

        key, _device = self._register_device(company)
        res = self.url_open(
            '/api/merchant_store/merchants',
            headers=self._auth_headers(key),
            timeout=60,
        )
        self.assertEqual(res.status_code, 404, res.text)

    def test_purchases_flat_orders_with_delivery_address_and_isolation(self):
        key_a, device_a = self._register_device(self.company_a)
        auth_json = self._auth_headers(key_a, content_type=True)
        auth = self._auth_headers(key_a)

        # 1) Compra solo tienda sin dirección guardada -> delivery_address None
        store_only = self.env['sale.order'].with_company(self.company_a).create({
            'partner_id': device_a.partner_id.id,
            'company_id': self.company_a.id,
            'order_bridge_origin': 'app',
            'order_line': [Command.create({
                'product_id': self.own_product_a.product_variant_id.id,
                'product_uom_qty': 1.0,
            })],
        })

        # Compra solo comercio sin dirección guardada -> delivery_address None
        no_addr_checkout_id = str(uuid.uuid4())
        no_addr_res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': no_addr_checkout_id,
                'lines': [
                    {'product_id': self.product_a.product_variant_id.id, 'qty': 1},
                ],
            }),
            headers=auth_json,
            timeout=60,
        )
        self.assertEqual(no_addr_res.status_code, 200, no_addr_res.text)
        no_addr_merchant_order = json.loads(no_addr_res.text)['orders'][0]
        self.assertIsNone(no_addr_merchant_order['delivery_address'])

        # Guardar dirección Tienda Apk del cliente antes de la compra mixta
        municipality = self.env['order_bridge.municipality'].sudo().create({
            'name': 'Playa Test',
            'company_id': self.company_a.id,
        })
        neighborhood = self.env['order_bridge.neighborhood'].sudo().create({
            'name': 'Miramar Test',
            'municipality_id': municipality.id,
        })
        self.env['order_bridge.partner_address'].sudo().create({
            'partner_id': device_a.partner_id.id,
            'street': 'Calle 5ta #123',
            'municipality_id': municipality.id,
            'neighborhood_id': neighborhood.id,
            'state': 'La Habana',
        })

        # 2) Compra mixta: pedido propio + órdenes de dos comercios (3 filas independientes)
        mixed_own = self.env['sale.order'].with_company(self.company_a).create({
            'partner_id': device_a.partner_id.id,
            'company_id': self.company_a.id,
            'order_bridge_origin': 'app',
            'order_line': [Command.create({
                'product_id': self.own_product_a.product_variant_id.id,
                'product_uom_qty': 1.0,
            })],
        })
        mixed_checkout_id = str(uuid.uuid4())
        mixed_res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': mixed_checkout_id,
                'order_bridge_order_id': mixed_own.id,
                'lines': [
                    {'product_id': self.product_a.product_variant_id.id, 'qty': 1},
                    {'product_id': self.product_a2.product_variant_id.id, 'qty': 2},
                ],
            }),
            headers=auth_json,
            timeout=60,
        )
        self.assertEqual(mixed_res.status_code, 200, mixed_res.text)
        mixed_merchant_orders = json.loads(mixed_res.text)['orders']
        self.assertEqual(
            {o['merchant_name'] for o in mixed_merchant_orders},
            {self.merchant_a.name, self.merchant_a2.name},
        )
        for m_order in mixed_merchant_orders:
            self.assertEqual(m_order['delivery_address']['street'], 'Calle 5ta #123')
            self.assertEqual(m_order['delivery_address']['municipality_name'], 'Playa Test')
            self.assertEqual(m_order['delivery_address']['neighborhood_name'], 'Miramar Test')
            self.assertEqual(m_order['delivery_address']['state'], 'La Habana')

        purchases_res = self.url_open(
            '/api/merchant_store/purchases',
            headers=auth,
            timeout=60,
        )
        self.assertEqual(purchases_res.status_code, 200, purchases_res.text)
        data = json.loads(purchases_res.text)
        # 5 órdenes independientes: store_only + no_addr_merchant_order + mixed_own + 2 mixed merchants
        self.assertEqual(data['total'], 5)
        self.assertEqual(len(data['items']), 5)
        for row in data['items']:
            self.assertEqual(set(row.keys()), {'source', 'order'})

        by_key = {(row['source'], row['order']['id']): row['order'] for row in data['items']}

        # Solo tienda (sin dirección)
        store_only_row = by_key[('store', store_only.id)]
        self.assertIsNone(store_only_row['delivery_address'])

        # Solo comercio (sin dirección)
        no_addr_row = by_key[('merchant', no_addr_merchant_order['id'])]
        self.assertEqual(no_addr_row['merchant_name'], self.merchant_a.name)
        self.assertIsNone(no_addr_row['delivery_address'])

        # Mixta: pedido propio y cada comercio como filas independientes con dirección
        mixed_own_row = by_key[('store', mixed_own.id)]
        self.assertEqual(mixed_own_row['delivery_address']['street'], 'Calle 5ta #123')

        for m_order in mixed_merchant_orders:
            m_row = by_key[('merchant', m_order['id'])]
            self.assertEqual(m_row['client_checkout_id'], mixed_checkout_id)
            self.assertEqual(m_row['delivery_address']['street'], 'Calle 5ta #123')
            self.assertEqual(m_row['delivery_address']['municipality_name'], 'Playa Test')
            self.assertEqual(m_row['delivery_address']['neighborhood_name'], 'Miramar Test')

        # Otro partner de la misma compañía no ve estas compras
        key_other, _ = self._register_device(self.company_a, phone='60777666')
        other_res = self.url_open(
            '/api/merchant_store/purchases',
            headers=self._auth_headers(key_other),
            timeout=60,
        )
        self.assertEqual(other_res.status_code, 200, other_res.text)
        self.assertEqual(json.loads(other_res.text)['total'], 0)

    def test_legacy_order_bridge_api_flow_with_merchant_store_installed(self):
        """Legacy mobile apps using /api/order_bridge/* keep working with merchant_store."""
        key_a, _device_a = self._register_device(self.company_a)
        auth = self._auth_headers(key_a)
        auth_json = self._auth_headers(key_a, content_type=True)
        own_variant_id = self.own_product_a.product_variant_id.id
        merchant_variant_id = self.product_a.product_variant_id.id

        # 1) Legacy catalog includes own product and excludes merchant product.
        catalog_res = self.url_open(
            '/api/order_bridge/products',
            headers=auth,
            timeout=60,
        )
        self.assertEqual(catalog_res.status_code, 200, catalog_res.text)
        catalog_ids = {item['id'] for item in json.loads(catalog_res.text)['items']}
        self.assertIn(own_variant_id, catalog_ids)
        self.assertNotIn(merchant_variant_id, catalog_ids)

        # 2) Legacy POST /api/order_bridge/orders creates own order and is idempotent.
        client_order_id_1 = str(uuid.uuid4())
        payload_1 = json.dumps({
            'client_order_id': client_order_id_1,
            'lines': [{'product_id': own_variant_id, 'qty': 1}],
        })
        create_res_1 = self.url_open(
            '/api/order_bridge/orders',
            data=payload_1,
            headers=auth_json,
            method='POST',
            timeout=60,
        )
        self.assertEqual(create_res_1.status_code, 200, create_res_1.text)
        created_1 = json.loads(create_res_1.text)
        self.assertEqual(set(created_1.keys()), set(OrderCreatedResponse.model_fields.keys()))
        self.assertFalse(any(k.startswith('merchant_') for k in created_1))

        order_1 = self.env['sale.order'].sudo().browse(created_1['id'])
        self.assertEqual(order_1.order_bridge_origin, 'app')
        self.assertFalse(order_1.merchant_id)

        retry_res_1 = self.url_open(
            '/api/order_bridge/orders',
            data=payload_1,
            headers=auth_json,
            method='POST',
            timeout=60,
        )
        self.assertEqual(retry_res_1.status_code, 200, retry_res_1.text)
        self.assertEqual(json.loads(retry_res_1.text)['id'], created_1['id'])

        # 3) Second legacy POST with another client_order_id creates a separate order.
        create_res_2 = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'lines': [{'product_id': own_variant_id, 'qty': 1}],
            }),
            headers=auth_json,
            method='POST',
            timeout=60,
        )
        self.assertEqual(create_res_2.status_code, 200, create_res_2.text)
        created_2 = json.loads(create_res_2.text)
        self.assertNotEqual(created_2['id'], created_1['id'])
        order_1.invalidate_recordset()
        own_line = order_1.order_line.filtered(
            lambda l: l.product_id.id == own_variant_id and not l.display_type
        )
        self.assertEqual(sum(own_line.mapped('product_uom_qty')), 1.0)
        order_2 = self.env['sale.order'].sudo().browse(created_2['id'])
        own_line_2 = order_2.order_line.filtered(
            lambda l: l.product_id.id == own_variant_id and not l.display_type
        )
        self.assertEqual(sum(own_line_2.mapped('product_uom_qty')), 1.0)

        # 4) Legacy POST rejects merchant products with 400.
        bad_res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'lines': [{'product_id': merchant_variant_id, 'qty': 1}],
            }),
            headers=auth_json,
            method='POST',
            timeout=60,
        )
        self.assertEqual(bad_res.status_code, 400, bad_res.text)

        # 5) Merchant checkouts (one linked to order 1, one merchant-only) create separate suborders.
        linked_checkout_res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'order_bridge_order_id': created_1['id'],
                'lines': [{'product_id': merchant_variant_id, 'qty': 1}],
            }),
            headers=auth_json,
            timeout=60,
        )
        self.assertEqual(linked_checkout_res.status_code, 200, linked_checkout_res.text)
        suborder_id = json.loads(linked_checkout_res.text)['orders'][0]['id']

        only_merchant_res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'lines': [{'product_id': merchant_variant_id, 'qty': 2}],
            }),
            headers=auth_json,
            timeout=60,
        )
        self.assertEqual(only_merchant_res.status_code, 200, only_merchant_res.text)
        only_merchant_data = json.loads(only_merchant_res.text)
        only_merchant_id = only_merchant_data['orders'][0]['id']
        self.assertNotEqual(only_merchant_id, suborder_id)
        suborder = self.env['sale.order'].sudo().browse(suborder_id)
        merchant_line = suborder.order_line.filtered(
            lambda l: l.product_id.id == merchant_variant_id and not l.display_type
        )
        self.assertEqual(sum(merchant_line.mapped('product_uom_qty')), 1.0)
        only_merchant_order = self.env['sale.order'].sudo().browse(only_merchant_id)
        only_merchant_line = only_merchant_order.order_line.filtered(
            lambda l: l.product_id.id == merchant_variant_id and not l.display_type
        )
        self.assertEqual(sum(only_merchant_line.mapped('product_uom_qty')), 2.0)

        # 6) Legacy GET /api/order_bridge/orders lists the two own orders.
        list_res = self.url_open(
            '/api/order_bridge/orders',
            headers=auth,
            timeout=60,
        )
        self.assertEqual(list_res.status_code, 200, list_res.text)
        list_data = json.loads(list_res.text)
        self.assertEqual(list_data['total'], 2)
        items_by_id = {item['id']: item for item in list_data['items']}
        self.assertEqual(set(items_by_id.keys()), {created_1['id'], created_2['id']})
        for item in list_data['items']:
            self.assertEqual(set(item.keys()), set(SaleOrderSummary.model_fields.keys()))
        self.assertAlmostEqual(
            items_by_id[created_1['id']]['amount_total'],
            created_1['amount_total'],
            places=2,
        )
        self.assertAlmostEqual(
            items_by_id[created_2['id']]['amount_total'],
            created_2['amount_total'],
            places=2,
        )
        self.assertEqual(
            items_by_id[created_1['id']]['store_state'],
            created_1['store_state'],
        )

        # 7) Legacy GET detail works for own order and returns 404 for a suborder.
        detail_res = self.url_open(
            f"/api/order_bridge/orders/{created_1['id']}",
            headers=auth,
            timeout=60,
        )
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(set(detail.keys()), set(SaleOrderDetailResponse.model_fields.keys()))
        self.assertEqual(len(detail['lines']), 1)
        self.assertEqual(detail['lines'][0]['product_id'], own_variant_id)
        self.assertEqual(detail['lines'][0]['qty'], 1.0)

        sub_detail_res = self.url_open(
            f'/api/order_bridge/orders/{suborder_id}',
            headers=auth,
            timeout=60,
        )
        self.assertEqual(sub_detail_res.status_code, 404, sub_detail_res.text)
