# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
from urllib.parse import urlparse

from odoo import Command
from odoo.tests.common import HttpCase, tagged

from ..utils.client_version import client_uses_legacy_flat_variants, parse_app_version

# 1x1 PNG (red) and 1x1 PNG (blue) — distinct so template vs variant images differ.
_PNG_RED = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)
_PNG_BLUE = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='
)


@tagged('post_install', '-at_install')
class TestOrderBridgeProductVariants(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1,
        )
        cls.attr_color = cls.env['product.attribute'].create({
            'name': 'Color OB Test',
            'create_variant': 'always',
        })
        cls.val_red = cls.env['product.attribute.value'].create({
            'name': 'Rojo OB',
            'attribute_id': cls.attr_color.id,
        })
        cls.val_blue = cls.env['product.attribute.value'].create({
            'name': 'Azul OB',
            'attribute_id': cls.attr_color.id,
        })

    def _register_device(self, phone):
        key = str(uuid.uuid4())
        res = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        return key

    def _set_stock(self, product, qty):
        self.env['stock.quant']._update_available_quantity(
            product, self.warehouse.lot_stock_id, qty,
        )

    def test_product_manager_implies_product_variant_group(self):
        user = self.env['res.users'].create({
            'name': 'Variant Manager User',
            'login': f'var_mgr_{uuid.uuid4().hex[:8]}',
            'group_ids': [Command.link(self.env.ref('product.group_product_manager').id)],
        })
        self.assertTrue(user.has_group('product.group_product_variant'))

    def test_simple_product_has_variants_false(self):
        tmpl = self.env['product.template'].create({
            'name': 'Producto Simple OB Var',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 10.0,
        })
        variant = tmpl.product_variant_id
        res = self.url_open('/api/order_bridge/products?search=Simple%20OB%20Var', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        row = next((x for x in data['items'] if x['id'] == variant.id), None)
        self.assertTrue(row)
        self.assertFalse(row['has_variants'])
        self.assertEqual(row['attributes'], [])
        self.assertEqual(row['variants'], [])

    def test_template_with_two_colors_grouped_and_orderable(self):
        tmpl = self.env['product.template'].create({
            'name': 'Camisa OB Var',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 20.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([self.val_red.id, self.val_blue.id])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        self.assertEqual(len(variants), 2)
        first_v, second_v = variants[0], variants[1]

        res = self.url_open('/api/order_bridge/products?search=Camisa%20OB%20Var', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        matching = [x for x in data['items'] if x['id'] in variants.ids]
        self.assertEqual(len(matching), 1)
        row = matching[0]
        self.assertEqual(row['id'], first_v.id)
        self.assertEqual(row['name'], 'Camisa OB Var')
        self.assertTrue(row['has_variants'])
        self.assertEqual(len(row['attributes']), 1)
        self.assertEqual(row['attributes'][0]['name'], 'Color OB Test')
        self.assertEqual(len(row['attributes'][0]['values']), 2)
        self.assertEqual([v['id'] for v in row['variants']], [first_v.id, second_v.id])

        # Search by attribute value name finds the template
        res_search = self.url_open('/api/order_bridge/products?search=Rojo%20OB', timeout=60)
        self.assertEqual(res_search.status_code, 200, res_search.text)
        search_ids = [x['id'] for x in json.loads(res_search.text)['items']]
        self.assertIn(first_v.id, search_ids)

        # Detail of second variant returns both variants with second selected as id
        detail_res = self.url_open(f'/api/order_bridge/products/{second_v.id}', timeout=60)
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(detail['id'], second_v.id)
        self.assertTrue(detail['has_variants'])
        self.assertEqual([v['id'] for v in detail['variants']], [first_v.id, second_v.id])

        # Ordering the chosen variant works
        key = self._register_device('55511223')
        order_res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': second_v.id, 'qty': 1}]}),
            headers={
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {key}',
            },
            timeout=60,
        )
        self.assertEqual(order_res.status_code, 200, order_res.text)
        order_id = json.loads(order_res.text)['id']
        order = self.env['sale.order'].sudo().browse(order_id)
        self.assertEqual(order.order_line.product_id, second_v)

    def test_storable_variant_without_stock_excluded_and_single_remaining_has_no_selector(self):
        tmpl = self.env['product.template'].create({
            'name': 'Zapatilla OB Stock',
            'sale_ok': True,
            'is_storable': True,
            'order_bridge_visible': True,
            'list_price': 50.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([self.val_red.id, self.val_blue.id])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        in_stock_v, out_of_stock_v = variants[0], variants[1]
        self._set_stock(in_stock_v, 5.0)

        res = self.url_open('/api/order_bridge/products?search=Zapatilla%20OB%20Stock', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        matching = [x for x in data['items'] if x['id'] in variants.ids]
        self.assertEqual(len(matching), 1)
        row = matching[0]
        self.assertEqual(row['id'], in_stock_v.id)
        self.assertFalse(row['has_variants'])
        self.assertEqual(row['variants'], [])
        self.assertEqual(row['name'], in_stock_v.display_name)

        # Out-of-stock variant detail returns 404
        res_404 = self.url_open(f'/api/order_bridge/products/{out_of_stock_v.id}', timeout=60)
        self.assertEqual(res_404.status_code, 404, res_404.text)

    def test_archived_variant_detail_returns_main_catalog_card(self):
        val_green = self.env['product.attribute.value'].create({
            'name': 'Verde OB Arch',
            'attribute_id': self.attr_color.id,
        })
        tmpl = self.env['product.template'].create({
            'name': 'Camisa Archivada OB',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 35.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([
                        self.val_red.id, self.val_blue.id, val_green.id,
                    ])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        self.assertEqual(len(variants), 3)
        archived_v = variants[0]
        remaining = variants[1:]
        # Force archive (unlink would remove the row; push links may still point here).
        archived_v.action_archive()
        self.assertFalse(archived_v.active)
        self.assertTrue(all(remaining.mapped('active')))

        detail_res = self.url_open(
            f'/api/order_bridge/products/{archived_v.id}',
            timeout=60,
        )
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(detail['id'], remaining[0].id)
        self.assertTrue(detail['has_variants'])
        self.assertEqual(
            [v['id'] for v in detail['variants']],
            remaining.ids,
        )

    def test_client_version_legacy_flat_variants_parser(self):
        self.assertEqual(parse_app_version('1.0.15'), (1, 0, 15))
        self.assertEqual(parse_app_version('1.0.15 apk'), (1, 0, 15))
        self.assertEqual(parse_app_version('1.0.0 web'), (1, 0, 0))
        self.assertEqual(parse_app_version('1.0'), (1, 0, 0))
        self.assertIsNone(parse_app_version(None))
        self.assertIsNone(parse_app_version(''))
        self.assertIsNone(parse_app_version('web'))

        self.assertTrue(client_uses_legacy_flat_variants('1.0.15'))
        self.assertTrue(client_uses_legacy_flat_variants('1.0.15 apk'))
        self.assertTrue(client_uses_legacy_flat_variants('1.0.0 web'))
        self.assertTrue(client_uses_legacy_flat_variants('0.9.99'))
        self.assertFalse(client_uses_legacy_flat_variants('1.0.16'))
        self.assertFalse(client_uses_legacy_flat_variants('1.0.16 apk'))
        self.assertFalse(client_uses_legacy_flat_variants('1.1.0 web'))
        self.assertFalse(client_uses_legacy_flat_variants(None))
        self.assertFalse(client_uses_legacy_flat_variants(''))

    def test_legacy_client_version_returns_flat_variants_and_newer_groups(self):
        tmpl = self.env['product.template'].create({
            'name': 'Pantalon OB Legacy',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 30.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.attr_color.id,
                    'value_ids': [Command.set([self.val_red.id, self.val_blue.id])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        first_v, second_v = variants[0], variants[1]

        for legacy_header in ('1.0.15', '1.0.15 apk'):
            res = self.url_open(
                '/api/order_bridge/products?search=Pantalon%20OB%20Legacy',
                headers={'X-App-Version': legacy_header},
                timeout=60,
            )
            self.assertEqual(res.status_code, 200, res.text)
            data = json.loads(res.text)
            matching = [x for x in data['items'] if x['id'] in variants.ids]
            self.assertEqual(len(matching), 2)
            by_id = {x['id']: x for x in matching}
            for v in (first_v, second_v):
                self.assertEqual(by_id[v.id]['name'], v.display_name)
                self.assertFalse(by_id[v.id]['has_variants'])
                self.assertEqual(by_id[v.id]['attributes'], [])
                self.assertEqual(by_id[v.id]['variants'], [])

        # Detail for legacy client returns only the requested variant without siblings
        detail_res = self.url_open(
            f'/api/order_bridge/products/{second_v.id}',
            headers={'X-App-Version': '1.0.15'},
            timeout=60,
        )
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(detail['id'], second_v.id)
        self.assertEqual(detail['name'], second_v.display_name)
        self.assertFalse(detail['has_variants'])
        self.assertEqual(detail['variants'], [])

        # 1.0.16 groups variants normally
        res_new = self.url_open(
            '/api/order_bridge/products?search=Pantalon%20OB%20Legacy',
            headers={'X-App-Version': '1.0.16'},
            timeout=60,
        )
        self.assertEqual(res_new.status_code, 200, res_new.text)
        data_new = json.loads(res_new.text)
        matching_new = [x for x in data_new['items'] if x['id'] in variants.ids]
        self.assertEqual(len(matching_new), 1)
        self.assertTrue(matching_new[0]['has_variants'])
        self.assertEqual(
            [v['id'] for v in matching_new[0]['variants']],
            [first_v.id, second_v.id],
        )

    def test_list_row_uses_template_image_when_has_variants(self):
        tmpl = self.env['product.template'].create({
            'name': 'Camisa Imagen Principal OB',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 25.0,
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
            '/api/order_bridge/products?search=Camisa%20Imagen%20Principal%20OB',
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        matching = [x for x in data['items'] if x['id'] in variants.ids]
        self.assertEqual(len(matching), 1)
        row = matching[0]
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

        parsed = urlparse(row['image_url'])
        path = parsed.path
        if parsed.query:
            path = f'{path}?{parsed.query}'
        img_res = self.url_open(path, timeout=60)
        self.assertEqual(img_res.status_code, 200, img_res.text)
        self.assertIn('image', (img_res.headers.get('Content-Type') or '').lower())
        disposition = img_res.headers.get('Content-Disposition') or ''
        self.assertNotIn('placeholder.png', disposition)
