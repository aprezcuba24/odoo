# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged

# 1x1 PNG (red) and 1x1 PNG (blue) — distinct so template vs variant images differ.
_PNG_RED = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)
_PNG_BLUE = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='
)


@tagged('post_install', '-at_install')
class TestMerchantStoreVariants(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({
            'name': 'Merchant Variants Co',
            'order_bridge_slug': 'merchant-variants-co',
        })
        app_ref = cls.env['ir.model.data'].search([
            ('module', '=', 'company_onboarding'),
            ('name', '=', 'optional_app_merchant_store'),
        ], limit=1)
        if app_ref:
            app = cls.env[app_ref.model].browse(app_ref.res_id)
            if app.exists() and app not in cls.company.optional_app_ids:
                cls.company.write({'optional_app_ids': [Command.link(app.id)]})
        cls.merchant_a = cls.env['merchant_store.merchant'].create({
            'name': 'Merchant Var A',
            'company_id': cls.company.id,
        })
        cls.merchant_b = cls.env['merchant_store.merchant'].create({
            'name': 'Merchant Var B',
            'company_id': cls.company.id,
        })
        cls.attr_color = cls.env['product.attribute'].create({
            'name': 'Color MS Test',
            'create_variant': 'always',
        })
        cls.val_red = cls.env['product.attribute.value'].create({
            'name': 'Rojo MS',
            'attribute_id': cls.attr_color.id,
        })
        cls.val_blue = cls.env['product.attribute.value'].create({
            'name': 'Azul MS',
            'attribute_id': cls.attr_color.id,
        })
        cls.partner = cls.env['res.partner'].create({
            'name': 'Cliente Var MS',
            'phone': '+5355599881',
            'company_id': cls.company.id,
        })
        cls.device_key = str(uuid.uuid4())
        cls.env['order_bridge.device'].create({
            'device_key': cls.device_key,
            'partner_id': cls.partner.id,
            'company_id': cls.company.id,
            'phone': '+5355599881',
        })

    def _headers(self):
        return {
            'Authorization': f'Bearer {self.device_key}',
            'Content-Type': 'application/json',
        }

    def test_merchant_variants_grouped_detail_and_checkout(self):
        tmpl_a = self.env['product.template'].with_company(self.company).create({
            'name': 'Camiseta Comercio',
            'merchant_id': self.merchant_a.id,
            'sale_ok': True,
            'list_price': 15.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([self.val_red.id, self.val_blue.id])],
                }),
            ],
        })
        tmpl_b = self.env['product.template'].with_company(self.company).create({
            'name': 'Gorra Otro Comercio',
            'merchant_id': self.merchant_b.id,
            'sale_ok': True,
            'list_price': 9.0,
        })
        own_tmpl = self.env['product.template'].with_company(self.company).create({
            'name': 'Producto Propio Aislado',
            'company_id': self.company.id,
            'order_bridge_visible': True,
            'sale_ok': True,
            'list_price': 10.0,
        })

        variants_a = tmpl_a.product_variant_ids.sorted('id')
        self.assertEqual(len(variants_a), 2)
        first_v, second_v = variants_a[0], variants_a[1]

        res = self.url_open(
            f'/api/merchant_store/products?merchant_id={self.merchant_a.id}',
            headers=self._headers(),
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data['total'], 1)
        row = data['items'][0]
        self.assertEqual(row['id'], first_v.id)
        self.assertEqual(row['name'], 'Camiseta Comercio')
        self.assertEqual(row['merchant_id'], self.merchant_a.id)
        self.assertTrue(row['has_variants'])
        self.assertEqual(len(row['attributes']), 1)
        self.assertEqual([v['id'] for v in row['variants']], [first_v.id, second_v.id])

        # Does not mix other merchant or own products
        all_variant_ids = [v['id'] for v in row['variants']]
        self.assertNotIn(tmpl_b.product_variant_id.id, all_variant_ids)
        self.assertNotIn(own_tmpl.product_variant_id.id, all_variant_ids)

        # Detail of second variant returns both variants
        detail_res = self.url_open(
            f'/api/merchant_store/products/{second_v.id}',
            headers=self._headers(),
            timeout=60,
        )
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(detail['id'], second_v.id)
        self.assertTrue(detail['has_variants'])
        self.assertEqual([v['id'] for v in detail['variants']], [first_v.id, second_v.id])

        # Checkout with chosen variant succeeds
        checkout_res = self.url_open(
            '/api/merchant_store/checkouts',
            data=json.dumps({
                'client_checkout_id': str(uuid.uuid4()),
                'lines': [{'product_id': second_v.id, 'qty': 2}],
            }),
            headers=self._headers(),
            timeout=60,
        )
        self.assertEqual(checkout_res.status_code, 200, checkout_res.text)
        orders = json.loads(checkout_res.text)['orders']
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]['lines'][0]['product_id'], second_v.id)

    def test_merchant_legacy_client_version_returns_flat_variants(self):
        tmpl = self.env['product.template'].with_company(self.company).create({
            'name': 'Chaqueta Comercio Legacy',
            'merchant_id': self.merchant_a.id,
            'sale_ok': True,
            'list_price': 40.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([self.val_red.id, self.val_blue.id])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        first_v, second_v = variants[0], variants[1]

        legacy_headers = {**self._headers(), 'X-App-Version': '1.0.15 web'}
        res = self.url_open(
            f'/api/merchant_store/products?merchant_id={self.merchant_a.id}&search=Chaqueta%20Comercio%20Legacy',
            headers=legacy_headers,
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data['total'], 2)
        by_id = {x['id']: x for x in data['items']}
        for v in (first_v, second_v):
            self.assertEqual(by_id[v.id]['name'], v.display_name)
            self.assertFalse(by_id[v.id]['has_variants'])
            self.assertEqual(by_id[v.id]['variants'], [])

        detail_res = self.url_open(
            f'/api/merchant_store/products/{second_v.id}',
            headers=legacy_headers,
            timeout=60,
        )
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(detail['id'], second_v.id)
        self.assertEqual(detail['name'], second_v.display_name)
        self.assertFalse(detail['has_variants'])
        self.assertEqual(detail['variants'], [])

        new_headers = {**self._headers(), 'X-App-Version': '1.0.16'}
        res_new = self.url_open(
            f'/api/merchant_store/products?merchant_id={self.merchant_a.id}&search=Chaqueta%20Comercio%20Legacy',
            headers=new_headers,
            timeout=60,
        )
        self.assertEqual(res_new.status_code, 200, res_new.text)
        data_new = json.loads(res_new.text)
        self.assertEqual(data_new['total'], 1)
        self.assertTrue(data_new['items'][0]['has_variants'])
        self.assertEqual(
            [v['id'] for v in data_new['items'][0]['variants']],
            [first_v.id, second_v.id],
        )

    def test_list_row_uses_template_image_when_has_variants(self):
        tmpl = self.env['product.template'].with_company(self.company).create({
            'name': 'Camiseta Imagen Principal MS',
            'merchant_id': self.merchant_a.id,
            'sale_ok': True,
            'list_price': 18.0,
            'image_1920': _PNG_RED,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([self.val_red.id, self.val_blue.id])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        first_v, second_v = variants[0], variants[1]
        first_v.write({'image_variant_1920': _PNG_BLUE})

        res = self.url_open(
            f'/api/merchant_store/products?merchant_id={self.merchant_a.id}'
            f'&search=Camiseta%20Imagen%20Principal%20MS',
            headers=self._headers(),
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data['total'], 1)
        row = data['items'][0]
        self.assertTrue(row['has_variants'])
        self.assertIn(
            f'/web/image/product.template/{tmpl.id}/image_512',
            row['image_url'] or '',
        )
        self.assertIn(
            f'/web/image/product.template/{tmpl.id}/image_128',
            row['image_thumbnail_url'] or '',
        )
        self.assertIn(
            f'/web/image/product.product/{first_v.id}/image_512',
            row['variants'][0]['image_url'] or '',
        )
        self.assertIn(
            f'/web/image/product.product/{second_v.id}/image_512',
            row['variants'][1]['image_url'] or '',
        )
