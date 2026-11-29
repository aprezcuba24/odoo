# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged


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
