# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
from urllib.parse import urlparse

from odoo.tests.common import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestOrderBridgeApi(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('es_ES')

    def test_register_and_status_flow(self):
        key = str(uuid.uuid4())
        payload = json.dumps({
            'phone': '60011122',
            'device_key': key,
        })
        res = self.url_open(
            '/api/order_bridge/register',
            data=payload,
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('status'), 'ok')
        self.assertIn('partner_id', data)
        self.assertFalse(data.get('validated'))
        partner = self.env['res.partner'].browse(data['partner_id'])
        self.assertEqual(partner.name, partner.phone)

        res2 = self.url_open(
            '/api/order_bridge/status',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res2.status_code, 200, res2.text)
        status_data = json.loads(res2.text)
        self.assertFalse(status_data.get('validated'))
        self.assertIs(status_data.get('early_adopter'), False)

        partner.write({'order_bridge_early_adopter': True})
        res3 = self.url_open(
            '/api/order_bridge/status',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res3.status_code, 200, res3.text)
        self.assertIs(json.loads(res3.text).get('early_adopter'), True)

    def test_last_activity_touch_on_status_and_throttle(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011133', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        device = self.env['order_bridge.device'].search([('device_key', '=', key)], limit=1)
        self.assertTrue(device)
        self.assertFalse(device.last_activity)

        res = self.url_open(
            '/api/order_bridge/status',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        device.invalidate_recordset(['last_activity'])
        self.assertTrue(device.last_activity)
        first_activity = device.last_activity

        # Immediate second touch must not overwrite (SQL min_interval throttle).
        device.order_bridge_touch_last_activity()
        device.invalidate_recordset(['last_activity'])
        self.assertEqual(device.last_activity, first_activity)

        # Calling again must not raise (best-effort / SKIP LOCKED contract).
        device.order_bridge_touch_last_activity()
        device.order_bridge_touch_last_activity()

    def test_apk_version_sync_on_register_status_and_optional_bearer_routes(self):
        key = str(uuid.uuid4())
        res = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60022233', 'device_key': key}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '2.1.0',
            },
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        device = self.env['order_bridge.device'].search([('device_key', '=', key)], limit=1)
        self.assertEqual(device.apk_version, '2.1.0')

        res_status = self.url_open(
            '/api/order_bridge/status',
            headers={
                'Authorization': f'Bearer {key}',
                'X-App-Version': '2.2.0',
            },
            timeout=60,
        )
        self.assertEqual(res_status.status_code, 200, res_status.text)
        device.invalidate_recordset(['apk_version'])
        self.assertEqual(device.apk_version, '2.2.0')

        self.env['product.template'].create({
            'name': 'Producto apk version test',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 1.0,
        })
        res_products = self.url_open(
            '/api/order_bridge/products',
            headers={
                'Authorization': f'Bearer {key}',
                'X-App-Version': '2.3.0',
            },
            timeout=60,
        )
        self.assertEqual(res_products.status_code, 200, res_products.text)
        device.invalidate_recordset(['apk_version'])
        self.assertEqual(device.apk_version, '2.3.0')

        res_no_header = self.url_open(
            '/api/order_bridge/status',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res_no_header.status_code, 200, res_no_header.text)
        device.invalidate_recordset(['apk_version'])
        self.assertEqual(device.apk_version, '2.3.0')
        self.assertEqual(device.client_channel, 'apk')

    def test_register_keeps_one_active_key_per_client_channel(self):
        phone = '60033344'
        Device = self.env['order_bridge.device']

        apk_key = str(uuid.uuid4())
        res_apk = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': apk_key}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '1.0.0 apk',
            },
            timeout=60,
        )
        self.assertEqual(res_apk.status_code, 200, res_apk.text)
        apk_device = Device.search([('device_key', '=', apk_key)], limit=1)
        self.assertTrue(apk_device.active)
        self.assertEqual(apk_device.client_channel, 'apk')
        apk_device.action_validate_phone()
        self.assertTrue(apk_device.phone_validated)

        web_key = str(uuid.uuid4())
        res_web = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': web_key}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '1.0.0 web',
            },
            timeout=60,
        )
        self.assertEqual(res_web.status_code, 200, res_web.text)
        apk_device.invalidate_recordset()
        web_device = Device.search([('device_key', '=', web_key)], limit=1)
        self.assertTrue(apk_device.active)
        self.assertTrue(apk_device.phone_validated)
        self.assertTrue(web_device.active)
        self.assertEqual(web_device.client_channel, 'web')
        self.assertFalse(web_device.phone_validated)

        apk_key_2 = str(uuid.uuid4())
        res_apk_2 = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': apk_key_2}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '1.1.0 apk',
            },
            timeout=60,
        )
        self.assertEqual(res_apk_2.status_code, 200, res_apk_2.text)
        apk_device.invalidate_recordset()
        web_device.invalidate_recordset()
        apk_device_2 = Device.search([('device_key', '=', apk_key_2)], limit=1)
        self.assertFalse(apk_device.active)
        self.assertTrue(web_device.active)
        self.assertTrue(apk_device_2.active)
        self.assertEqual(apk_device_2.client_channel, 'apk')
        self.assertFalse(apk_device_2.phone_validated)

        web_key_2 = str(uuid.uuid4())
        res_web_2 = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': web_key_2}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '1.1.0 web',
            },
            timeout=60,
        )
        self.assertEqual(res_web_2.status_code, 200, res_web_2.text)
        web_device.invalidate_recordset()
        apk_device_2.invalidate_recordset()
        web_device_2 = Device.search([('device_key', '=', web_key_2)], limit=1)
        self.assertFalse(web_device.active)
        self.assertTrue(apk_device_2.active)
        self.assertTrue(web_device_2.active)
        self.assertEqual(web_device_2.client_channel, 'web')

        # Unidentified channel (no tokens) → apk slot.
        apk_key_3 = str(uuid.uuid4())
        res_plain = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': apk_key_3}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '2.1.0',
            },
            timeout=60,
        )
        self.assertEqual(res_plain.status_code, 200, res_plain.text)
        apk_device_2.invalidate_recordset()
        web_device_2.invalidate_recordset()
        apk_device_3 = Device.search([('device_key', '=', apk_key_3)], limit=1)
        self.assertFalse(apk_device_2.active)
        self.assertTrue(web_device_2.active)
        self.assertTrue(apk_device_3.active)
        self.assertEqual(apk_device_3.client_channel, 'apk')

        # Both tokens → apk (unidentifiable).
        apk_key_4 = str(uuid.uuid4())
        res_both = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': apk_key_4}),
            headers={
                'Content-Type': 'application/json',
                'X-App-Version': '3.0.0 apk web',
            },
            timeout=60,
        )
        self.assertEqual(res_both.status_code, 200, res_both.text)
        apk_device_3.invalidate_recordset()
        web_device_2.invalidate_recordset()
        apk_device_4 = Device.search([('device_key', '=', apk_key_4)], limit=1)
        self.assertFalse(apk_device_3.active)
        self.assertTrue(web_device_2.active)
        self.assertTrue(apk_device_4.active)
        self.assertEqual(apk_device_4.client_channel, 'apk')

        # Missing X-App-Version → apk.
        apk_key_5 = str(uuid.uuid4())
        res_missing = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': apk_key_5}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(res_missing.status_code, 200, res_missing.text)
        apk_device_4.invalidate_recordset()
        web_device_2.invalidate_recordset()
        apk_device_5 = Device.search([('device_key', '=', apk_key_5)], limit=1)
        self.assertFalse(apk_device_4.active)
        self.assertTrue(web_device_2.active)
        self.assertTrue(apk_device_5.active)
        self.assertEqual(apk_device_5.client_channel, 'apk')

        res_status_web = self.url_open(
            '/api/order_bridge/status',
            headers={'Authorization': f'Bearer {web_key_2}'},
            timeout=60,
        )
        self.assertEqual(res_status_web.status_code, 200, res_status_web.text)
        res_status_old_apk = self.url_open(
            '/api/order_bridge/status',
            headers={'Authorization': f'Bearer {apk_key_4}'},
            timeout=60,
        )
        self.assertEqual(res_status_old_apk.status_code, 401, res_status_old_apk.text)

    def test_profile_put_get_and_patch(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60099988', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        m = self.env['order_bridge.municipality'].create({'name': 'Municipio X'})
        n1 = self.env['order_bridge.neighborhood'].create({
            'name': 'Col Norte',
            'municipality_id': m.id,
        })
        n2 = self.env['order_bridge.neighborhood'].create({
            'name': 'Col Sur',
            'municipality_id': m.id,
        })
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        put_body = json.dumps({
            'name': 'Profile Customer',
            'address': {
                'street': 'Calle Principal 10',
                'municipality_id': m.id,
                'neighborhood_id': n1.id,
                'state': 'Estado Y',
            },
        })
        r_put = self.url_open(
            '/api/order_bridge/profile',
            data=put_body,
            headers=auth,
            timeout=60,
            method='PUT',
        )
        self.assertEqual(r_put.status_code, 200, r_put.text)
        j_put = json.loads(r_put.text)
        self.assertEqual(j_put.get('name'), 'Profile Customer')
        addr = j_put.get('address') or {}
        self.assertEqual(addr.get('street'), 'Calle Principal 10')
        self.assertEqual(addr.get('municipality_id'), m.id)
        self.assertEqual(addr.get('neighborhood_id'), n1.id)

        r_patch = self.url_open(
            '/api/order_bridge/profile',
            data=json.dumps({'address': {'neighborhood_id': n2.id, 'municipality_id': m.id}}),
            headers=auth,
            timeout=60,
            method='PATCH',
        )
        self.assertEqual(r_patch.status_code, 200, r_patch.text)
        j_patch = json.loads(r_patch.text)
        self.assertEqual((j_patch.get('address') or {}).get('neighborhood_id'), n2.id)
        self.assertEqual((j_patch.get('address') or {}).get('street'), 'Calle Principal 10')

    def test_profile_patch_address_street_without_municipality_neighborhood_returns_400(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60077766', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        m = self.env['order_bridge.municipality'].create({'name': 'Mun Patch'})
        self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Patch',
            'municipality_id': m.id,
        })
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        res = self.url_open(
            '/api/order_bridge/profile',
            data=json.dumps({'address': {'street': 'Solo calle sin ubicación'}}),
            headers=auth,
            timeout=60,
            method='PATCH',
        )
        self.assertEqual(res.status_code, 400, res.text)
        body = json.loads(res.text)
        self.assertEqual(body.get('error'), 'validation')
        self.assertIn('municipio', (body.get('message') or '').lower())
        self.assertIn('barrio', (body.get('message') or '').lower())

    def test_municipalities_public_list(self):
        m = self.env['order_bridge.municipality'].create({'name': 'Mun API'})
        self.env['order_bridge.neighborhood'].create({
            'name': 'Bar 1',
            'municipality_id': m.id,
        })
        res = self.url_open('/api/order_bridge/municipalities', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertIn('items', data)
        self.assertGreaterEqual(data.get('total', 0), 1)
        row = next((x for x in data['items'] if x['id'] == m.id), None)
        self.assertTrue(row)
        self.assertEqual(len(row['neighborhoods']), 1)
        self.assertEqual(row['neighborhoods'][0]['name'], 'Bar 1')

    def test_products_public_without_device_key(self):
        self.env['product.template'].create({
            'name': 'Producto catálogo Tienda Apk',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 1.0,
        })
        res = self.url_open('/api/order_bridge/products', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertIn('items', data)
        self.assertNotIn('pos_config_id', data)
        self.assertGreaterEqual(data.get('total', 0), 1)

    def test_settings_get_shop_phone(self):
        company = self.env.company.sudo()
        rec = self.env['order_bridge.general_settings'].sudo()._get_or_create_for_company(company)
        rec.write({'shop_phone': '+34 900 111 222'})
        res = self.url_open('/api/order_bridge/settings', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('shop_phone'), '+34 900 111 222')

    def test_register_missing_device_key_returns_400(self):
        res = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011120'}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 400, res.text)
        body = json.loads(res.text)
        self.assertEqual(body.get('error'), 'validation')
        self.assertIn('details', body)
        msg = body.get('message') or ''
        details_msg = (body.get('details') or [{}])[0].get('msg') or ''
        self.assertTrue(
            'obligatorio' in msg.lower() or 'obligatorio' in details_msg.lower(),
            f'Expected Spanish validation message, got message={msg!r} details={details_msg!r}',
        )

    def test_orders_post_requires_device_auth(self):
        res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': 1, 'qty': 1}]}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
            method='POST',
        )
        self.assertEqual(res.status_code, 401, res.text)

    def test_orders_post_storable_insufficient_stock_returns_400_after_first_confirmed(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011224', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        tmpl = self.env['product.template'].create({
            'name': 'Storable OB stock test',
            'sale_ok': True,
            'order_bridge_visible': True,
            'is_storable': True,
            'list_price': 10.0,
        })
        product = tmpl.product_variant_id
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.assertTrue(wh)
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id,
            'location_id': wh.lot_stock_id.id,
            'inventory_quantity': 1.0,
        }).action_apply_inventory()

        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        ok = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 1}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        created = json.loads(ok.text)
        self.assertEqual(created.get('state'), 'sale')
        self.assertIn('delivery_status', created)
        self.assertIn('effective_date', created)
        self.assertEqual(created.get('delivery_status'), 'pending')
        self.assertIsNone(created.get('effective_date'))
        self.assertEqual(created.get('store_state'), 'reviewing')

        bad = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 1}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(bad.status_code, 400, bad.text)
        payload = json.loads(bad.text)
        self.assertEqual(payload.get('error'), 'insufficient_stock')
        products = payload.get('products')
        self.assertIsInstance(products, list)
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].get('product_id'), product.id)
        self.assertEqual(products[0].get('available_qty'), 0.0)

    def test_orders_post_digital_payment_optional_default_false(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011235', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        tmpl = self.env['product.template'].create({
            'name': 'Digital payment omit OB test',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 5.0,
        })
        product = tmpl.product_variant_id
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        omit = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 1}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(omit.status_code, 200, omit.text)
        omit_body = json.loads(omit.text)
        self.assertFalse(omit_body.get('digital_payment'))
        omit_order = self.env['sale.order'].browse(omit_body['id'])
        self.assertFalse(omit_order.order_bridge_digital_payment)
        # Leave reviewing so the next POST creates a separate order for the flag case.
        omit_order.action_order_bridge_negotiate()

        flagged = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'lines': [{'product_id': product.id, 'qty': 1}],
                'digital_payment': True,
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(flagged.status_code, 200, flagged.text)
        flagged_body = json.loads(flagged.text)
        self.assertTrue(flagged_body.get('digital_payment'))
        flagged_order = self.env['sale.order'].browse(flagged_body['id'])
        self.assertTrue(flagged_order.order_bridge_digital_payment)
        self.assertNotEqual(flagged_order.id, omit_order.id)
        flagged_order.action_order_bridge_negotiate()

        null_res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'lines': [{'product_id': product.id, 'qty': 1}],
                'digital_payment': None,
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(null_res.status_code, 200, null_res.text)
        null_body = json.loads(null_res.text)
        self.assertFalse(null_body.get('digital_payment'))
        self.assertNotEqual(null_body['id'], flagged_order.id)

    def test_orders_post_idempotent_with_client_order_id(self):
        key = str(uuid.uuid4())
        client_order_id = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011225', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        tmpl = self.env['product.template'].create({
            'name': 'Idempotent OB test',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 5.0,
        })
        product = tmpl.product_variant_id
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        body = json.dumps({
            'client_order_id': client_order_id,
            'lines': [{'product_id': product.id, 'qty': 1}],
        })
        first = self.url_open(
            '/api/order_bridge/orders',
            data=body,
            headers=auth,
            method='POST',
            timeout=60,
        )
        second = self.url_open(
            '/api/order_bridge/orders',
            data=body,
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        created_first = json.loads(first.text)
        created_second = json.loads(second.text)
        self.assertEqual(created_first.get('id'), created_second.get('id'))
        self.assertEqual(created_first.get('order_ref'), created_second.get('order_ref'))
        count = self.env['sale.order'].search_count([
            ('order_bridge_device_id.device_key', '=', key),
            ('order_bridge_client_order_id', '=', client_order_id),
        ])
        self.assertEqual(count, 1)

    def test_orders_post_second_different_client_order_id_fails_when_stock_exhausted(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011227', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        tmpl = self.env['product.template'].create({
            'name': 'Second client_order_id OB stock test',
            'sale_ok': True,
            'order_bridge_visible': True,
            'is_storable': True,
            'list_price': 10.0,
        })
        product = tmpl.product_variant_id
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.assertTrue(wh)
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id,
            'location_id': wh.lot_stock_id.id,
            'inventory_quantity': 1.0,
        }).action_apply_inventory()

        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        first = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'lines': [{'product_id': product.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        second = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'lines': [{'product_id': product.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 400, second.text)
        payload = json.loads(second.text)
        self.assertEqual(payload.get('error'), 'insufficient_stock')
        order_count = self.env['sale.order'].search_count([
            ('order_bridge_device_id.device_key', '=', key),
            ('order_bridge_origin', '=', 'app'),
        ])
        self.assertEqual(order_count, 1)

    def test_orders_post_storable_two_sublocations_reserves_and_lowers_free_qty(self):
        """Stock split across two internal locations: validate aggregate, reserve on confirm."""
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011226', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        tmpl = self.env['product.template'].create({
            'name': 'Storable OB two sublocs',
            'sale_ok': True,
            'order_bridge_visible': True,
            'is_storable': True,
            'list_price': 10.0,
        })
        product = tmpl.product_variant_id
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.assertTrue(wh)
        Location = self.env['stock.location']
        subloc_a = Location.create({
            'name': 'OB Shelf A',
            'location_id': wh.lot_stock_id.id,
            'usage': 'internal',
        })
        subloc_b = Location.create({
            'name': 'OB Shelf B',
            'location_id': wh.lot_stock_id.id,
            'usage': 'internal',
        })
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        Quant.create({
            'product_id': product.id,
            'location_id': subloc_a.id,
            'inventory_quantity': 3.0,
        }).action_apply_inventory()
        Quant.create({
            'product_id': product.id,
            'location_id': subloc_b.id,
            'inventory_quantity': 7.0,
        }).action_apply_inventory()

        precision = self.env['decimal.precision'].precision_get('Product Unit')
        free_before = product.with_context(warehouse_id=wh.id).free_qty
        self.assertEqual(free_before, 10.0)

        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        ok = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 8}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        created = json.loads(ok.text)
        self.assertEqual(created.get('state'), 'sale')

        order = self.env['sale.order'].browse(created['id'])
        self.assertEqual(order.warehouse_id, wh)
        stock_locs = Location.search([('id', 'child_of', wh.view_location_id.id)])
        stock_moves = order.picking_ids.move_ids.filtered(
            lambda m: m.product_id == product and m.location_id in stock_locs,
        )
        self.assertTrue(stock_moves)
        move_lines = stock_moves.move_line_ids
        self.assertTrue(move_lines)
        reserved_qty = sum(move_lines.mapped('quantity'))
        self.assertAlmostEqual(reserved_qty, 8.0, places=precision)
        reserved_locations = move_lines.location_id
        self.assertGreaterEqual(len(reserved_locations), 2)
        self.assertIn(subloc_a, reserved_locations)
        self.assertIn(subloc_b, reserved_locations)

        free_after = product.with_context(warehouse_id=wh.id).free_qty
        self.assertAlmostEqual(free_after, 2.0, places=precision)

        bad = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 3}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(bad.status_code, 400, bad.text)
        payload = json.loads(bad.text)
        self.assertEqual(payload.get('error'), 'insufficient_stock')
        self.assertEqual(payload['products'][0]['product_id'], product.id)
        self.assertAlmostEqual(payload['products'][0]['available_qty'], 2.0, places=precision)

    def test_orders_post_storable_two_sublocations_pick_ship_warehouse(self):
        """With pick+ship, reservation runs on PICK (internal), not only outgoing."""
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011227', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.assertTrue(wh)
        original_steps = wh.delivery_steps
        if original_steps != 'pick_ship':
            wh.delivery_steps = 'pick_ship'

        tmpl = self.env['product.template'].create({
            'name': 'Storable OB pick ship sublocs',
            'sale_ok': True,
            'order_bridge_visible': True,
            'is_storable': True,
            'list_price': 10.0,
        })
        product = tmpl.product_variant_id
        Location = self.env['stock.location']
        subloc_a = Location.create({
            'name': 'OB Pick Shelf A',
            'location_id': wh.lot_stock_id.id,
            'usage': 'internal',
        })
        subloc_b = Location.create({
            'name': 'OB Pick Shelf B',
            'location_id': wh.lot_stock_id.id,
            'usage': 'internal',
        })
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        Quant.create({
            'product_id': product.id,
            'location_id': subloc_a.id,
            'inventory_quantity': 3.0,
        }).action_apply_inventory()
        Quant.create({
            'product_id': product.id,
            'location_id': subloc_b.id,
            'inventory_quantity': 7.0,
        }).action_apply_inventory()

        precision = self.env['decimal.precision'].precision_get('Product Unit')
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        ok = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 8}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        order = self.env['sale.order'].browse(json.loads(ok.text)['id'])
        pick_picking = order.picking_ids.filtered(
            lambda p: p.picking_type_id == wh.pick_type_id,
        )
        self.assertTrue(pick_picking)
        pick_moves = pick_picking.move_ids.filtered(lambda m: m.product_id == product)
        self.assertTrue(pick_moves)
        self.assertGreater(sum(pick_moves.move_line_ids.mapped('quantity')), 0.0)
        self.assertAlmostEqual(
            product.with_context(warehouse_id=wh.id).free_qty,
            2.0,
            places=precision,
        )

        if original_steps != 'pick_ship':
            wh.delivery_steps = original_steps

    def test_orders_get_list_includes_delivery_fields(self):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011225', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        tmpl = self.env['product.template'].create({
            'name': 'Storable OB delivery list test',
            'sale_ok': True,
            'order_bridge_visible': True,
            'is_storable': True,
            'list_price': 10.0,
        })
        product = tmpl.product_variant_id
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.assertTrue(wh)
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id,
            'location_id': wh.lot_stock_id.id,
            'inventory_quantity': 5.0,
        }).action_apply_inventory()

        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        post = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 1}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(post.status_code, 200, post.text)

        res = self.url_open(
            '/api/order_bridge/orders',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        items = data.get('items') or []
        self.assertTrue(items)
        row = items[0]
        self.assertIn('delivery_status', row)
        self.assertIn('effective_date', row)
        self.assertEqual(row.get('delivery_status'), 'pending')
        self.assertEqual(row.get('store_state'), 'reviewing')

    def test_order_detail_includes_line_product_images(self):
        png_b64 = (
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        tmpl = self.env['product.template'].create({
            'name': 'Servicio imagen detalle pedido',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 3.0,
            'type': 'service',
            'image_1920': png_b64,
        })
        product = tmpl.product_variant_id
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011555', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        post = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({'lines': [{'product_id': product.id, 'qty': 1}]}),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(post.status_code, 200, post.text)
        order_id = json.loads(post.text)['id']
        res = self.url_open(
            f'/api/order_bridge/orders/{order_id}',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        detail = json.loads(res.text)
        lines = detail.get('lines') or []
        self.assertTrue(lines)
        self.assertIn(f'/web/image/product.product/{product.id}/image_512', lines[0].get('image_url') or '')

    def test_products_list_includes_image_urls_and_public_image_loads(self):
        png_b64 = (
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        tmpl = self.env['product.template'].create({
            'name': 'Producto con imagen OB',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 1.0,
            'image_1920': png_b64,
        })
        product = tmpl.product_variant_id
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011444', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        res = self.url_open(
            '/api/order_bridge/products',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        row = next((x for x in data['items'] if x['id'] == product.id), None)
        self.assertTrue(row)
        self.assertTrue(row.get('image_url'))
        self.assertTrue(row.get('image_thumbnail_url'))
        self.assertIn(f'/web/image/product.product/{product.id}/image_512', row['image_url'])
        self.assertIn(f'/web/image/product.product/{product.id}/image_128', row['image_thumbnail_url'])
        parsed = urlparse(row['image_url'])
        path = parsed.path
        if parsed.query:
            path = f'{path}?{parsed.query}'
        img_res = self.url_open(path, timeout=60)
        self._assert_public_image_is_real(img_res)

    def test_banners_list_empty_and_with_image_loads(self):
        res_empty = self.url_open('/api/order_bridge/banners', timeout=60)
        self.assertEqual(res_empty.status_code, 200, res_empty.text)
        empty = json.loads(res_empty.text)
        self.assertEqual(empty.get('total'), 0)
        self.assertEqual(empty.get('items'), [])

        png_b64 = (
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        banner = self.env['order_bridge.banner'].create({
            'title': 'Banner OB',
            'company_id': self.env.company.id,
            'image': png_b64,
            'active': True,
        })
        res = self.url_open('/api/order_bridge/banners', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('total'), 1)
        items = data.get('items') or []
        self.assertEqual(len(items), 1)
        row = items[0]
        self.assertEqual(row.get('title'), 'Banner OB')
        self.assertTrue(row.get('image_url'))
        self.assertTrue(row.get('image_thumbnail_url'))
        self.assertIn(f'/web/image/order_bridge.banner/{banner.id}/image/512x0', row['image_url'])
        self.assertIn(f'/web/image/order_bridge.banner/{banner.id}/image/128x128', row['image_thumbnail_url'])
        parsed = urlparse(row['image_url'])
        path = parsed.path
        if parsed.query:
            path = f'{path}?{parsed.query}'
        img_res = self.url_open(path, timeout=60)
        self._assert_public_image_is_real(img_res)

    def _assert_public_image_is_real(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('image', (response.headers.get('Content-Type') or '').lower())
        disposition = response.headers.get('Content-Disposition') or ''
        self.assertNotIn('placeholder.png', disposition)

    def _assert_public_image_is_placeholder(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        disposition = response.headers.get('Content-Disposition') or ''
        self.assertIn('placeholder.png', disposition)

    def test_public_image_other_company_returns_real_photo(self):
        png_b64 = (
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        company_b = self.env['res.company'].create({
            'name': 'OB Image Co B',
            'order_bridge_slug': 'ob-image-co-b',
        })
        try:
            tmpl = self.env['product.template'].with_company(company_b).create({
                'name': 'Producto imagen otra compañía',
                'sale_ok': True,
                'order_bridge_visible': True,
                'list_price': 4.0,
                'company_id': company_b.id,
                'image_1920': png_b64,
            })
            product = tmpl.product_variant_id
            banner = self.env['order_bridge.banner'].create({
                'title': 'Banner otra compañía',
                'company_id': company_b.id,
                'image': png_b64,
                'active': True,
            })
            product_res = self.url_open(
                f'/web/image/product.product/{product.id}/image_128',
                timeout=60,
            )
            self._assert_public_image_is_real(product_res)
            tmpl_res = self.url_open(
                f'/web/image/product.template/{tmpl.id}/image_128',
                timeout=60,
            )
            self._assert_public_image_is_real(tmpl_res)
            banner_res = self.url_open(
                f'/web/image/order_bridge.banner/{banner.id}/image/128x128',
                timeout=60,
            )
            self._assert_public_image_is_real(banner_res)
        finally:
            company_b.active = False

    def test_public_image_hidden_product_and_inactive_banner_are_placeholder(self):
        png_b64 = (
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        tmpl = self.env['product.template'].create({
            'name': 'Producto oculto imagen OB',
            'sale_ok': True,
            'order_bridge_visible': False,
            'list_price': 1.0,
            'image_1920': png_b64,
        })
        product = tmpl.product_variant_id
        banner = self.env['order_bridge.banner'].create({
            'title': 'Banner inactivo OB',
            'company_id': self.env.company.id,
            'image': png_b64,
            'active': False,
        })
        product_res = self.url_open(
            f'/web/image/product.product/{product.id}/image_128',
            timeout=60,
        )
        self._assert_public_image_is_placeholder(product_res)
        banner_res = self.url_open(
            f'/web/image/order_bridge.banner/{banner.id}/image/128x128',
            timeout=60,
        )
        self._assert_public_image_is_placeholder(banner_res)

    def test_products_search_by_name_returns_matching_results(self):
        self.env['product.template'].create({
            'name': 'Arroz integral premium',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 2.5,
        })
        self.env['product.template'].create({
            'name': 'Aceite de oliva virgen',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 5.0,
        })
        res = self.url_open('/api/order_bridge/products?search=arroz', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertIn('items', data)
        names = [item['name'] for item in data['items']]
        self.assertTrue(
            any('Arroz' in n or 'arroz' in n for n in names),
            f'Expected a product with "arroz" in name, got: {names}',
        )
        self.assertFalse(
            any('Aceite' in n for n in names),
            f'Expected no "Aceite" product in results, got: {names}',
        )

    def test_products_search_case_insensitive(self):
        self.env['product.template'].create({
            'name': 'Leche entera UHT',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 1.2,
        })
        res = self.url_open('/api/order_bridge/products?search=LECHE', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        names = [item['name'] for item in data['items']]
        self.assertTrue(
            any('Leche' in n or 'leche' in n or 'LECHE' in n for n in names),
            f'Expected a product with "Leche" in name (case-insensitive), got: {names}',
        )

    def test_products_search_no_match_returns_empty(self):
        res = self.url_open(
            '/api/order_bridge/products?search=xyzproductoquenoexiste123', timeout=60
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('total'), 0)
        self.assertEqual(data.get('items'), [])

    def test_products_search_combined_with_category_id(self):
        categ = self.env['product.category'].create({'name': 'Bebidas OB Test'})
        self.env['product.template'].create({
            'name': 'Agua mineral sin gas',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 0.8,
            'categ_id': categ.id,
        })
        self.env['product.template'].create({
            'name': 'Agua con gas',
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': 0.9,
        })
        res = self.url_open(
            f'/api/order_bridge/products?search=agua&category_id={categ.id}', timeout=60
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        names = [item['name'] for item in data['items']]
        self.assertTrue(
            any('mineral' in n.lower() for n in names),
            f'Expected "Agua mineral sin gas" in results, got: {names}',
        )
        self.assertFalse(
            any('con gas' in n.lower() for n in names),
            f'"Agua con gas" should not appear (wrong category), got: {names}',
        )

    def test_products_invalid_category_id_returns_400(self):
        key = str(uuid.uuid4())
        reg = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': '60011333', 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(reg.status_code, 200, reg.text)
        res = self.url_open(
            '/api/order_bridge/products?category_id=not_int',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 400, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('error'), 'validation')
        self.assertIn('details', data)
        msg = data.get('message') or ''
        details_msg = (data.get('details') or [{}])[0].get('msg') or ''
        self.assertTrue(
            'entero' in msg.lower() or 'entero' in details_msg.lower(),
            f'Expected Spanish int parsing message, got message={msg!r} details={details_msg!r}',
        )

    def _order_bridge_register_device(self, phone='60011400'):
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({'phone': phone, 'device_key': key}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        return key

    def _order_bridge_create_visible_product(self, name, list_price):
        tmpl = self.env['product.template'].create({
            'name': name,
            'sale_ok': True,
            'order_bridge_visible': True,
            'list_price': list_price,
            'taxes_id': [(6, 0, [])],
        })
        return tmpl.product_variant_id

    def _order_bridge_create_promo_program(self, code='TEST10', discount=10):
        self.env['loyalty.program'].search([]).sudo().write({'active': False})
        return self.env['loyalty.program'].create({
            'name': 'OB API promo test',
            'program_type': 'promo_code',
            'applies_on': 'current',
            'trigger': 'with_code',
            'rule_ids': [(0, 0, {'mode': 'with_code', 'code': code})],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': discount,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
                'required_points': 1,
            })],
        })

    def test_orders_post_without_promo_code_regression(self):
        key = self._order_bridge_register_device('60011401')
        product = self._order_bridge_create_visible_product('No promo OB test', 100.0)
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'lines': [{'product_id': product.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('amount_total'), 100.0)
        self.assertIsNone(data.get('promo_code'))
        self.assertIsNone(data.get('discount_amount'))

    def test_orders_post_valid_promo_code_applies_discount(self):
        self._order_bridge_create_promo_program()
        key = self._order_bridge_register_device('60011402')
        product = self._order_bridge_create_visible_product('Promo OB test', 100.0)
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'promo_code': 'TEST10',
                'lines': [{'product_id': product.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = json.loads(res.text)
        self.assertEqual(data.get('amount_total'), 90.0)
        self.assertEqual(data.get('promo_code'), 'TEST10')
        self.assertEqual(data.get('discount_amount'), 10.0)
        order = self.env['sale.order'].browse(data['id'])
        self.assertTrue(order.order_line.filtered('is_reward_line'))
        self.assertEqual(order.order_bridge_promo_code, 'TEST10')

    def test_orders_get_list_and_detail_include_promo_fields(self):
        self._order_bridge_create_promo_program()
        key = self._order_bridge_register_device('60011405')
        product = self._order_bridge_create_visible_product('Promo GET OB test', 100.0)
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        post = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'promo_code': 'TEST10',
                'lines': [{'product_id': product.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(post.status_code, 200, post.text)
        order_id = json.loads(post.text)['id']
        list_res = self.url_open(
            '/api/order_bridge/orders',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(list_res.status_code, 200, list_res.text)
        items = json.loads(list_res.text).get('items') or []
        row = next((i for i in items if i.get('id') == order_id), None)
        self.assertIsNotNone(row)
        self.assertEqual(row.get('promo_code'), 'TEST10')
        self.assertEqual(row.get('discount_amount'), 10.0)
        detail_res = self.url_open(
            f'/api/order_bridge/orders/{order_id}',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(detail_res.status_code, 200, detail_res.text)
        detail = json.loads(detail_res.text)
        self.assertEqual(detail.get('promo_code'), 'TEST10')
        self.assertEqual(detail.get('discount_amount'), 10.0)

    def test_orders_post_invalid_promo_code_returns_400(self):
        self._order_bridge_create_promo_program()
        key = self._order_bridge_register_device('60011403')
        product = self._order_bridge_create_visible_product('Invalid promo OB test', 50.0)
        client_order_id = str(uuid.uuid4())
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        res = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': client_order_id,
                'promo_code': 'INVALID_CODE',
                'lines': [{'product_id': product.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(res.status_code, 400, res.text)
        body = json.loads(res.text)
        self.assertEqual(body.get('error'), 'validation')
        msg = (body.get('message') or '').lower()
        self.assertIn('válido', msg)
        self.assertNotIn('this code is invalid', msg)
        count = self.env['sale.order'].search_count([
            ('order_bridge_device_id.device_key', '=', key),
            ('order_bridge_client_order_id', '=', client_order_id),
        ])
        self.assertEqual(count, 0)

    def test_orders_post_promo_code_idempotent_ignores_retry_code(self):
        self._order_bridge_create_promo_program(code='FIRST10')
        key = self._order_bridge_register_device('60011404')
        product = self._order_bridge_create_visible_product('Promo idempotent OB test', 100.0)
        client_order_id = str(uuid.uuid4())
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        first_body = json.dumps({
            'client_order_id': client_order_id,
            'promo_code': 'FIRST10',
            'lines': [{'product_id': product.id, 'qty': 1}],
        })
        second_body = json.dumps({
            'client_order_id': client_order_id,
            'promo_code': 'OTHER_CODE',
            'lines': [{'product_id': product.id, 'qty': 1}],
        })
        first = self.url_open(
            '/api/order_bridge/orders',
            data=first_body,
            headers=auth,
            method='POST',
            timeout=60,
        )
        second = self.url_open(
            '/api/order_bridge/orders',
            data=second_body,
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        created_first = json.loads(first.text)
        created_second = json.loads(second.text)
        self.assertEqual(created_first.get('id'), created_second.get('id'))
        self.assertEqual(created_first.get('amount_total'), 90.0)
        self.assertEqual(created_second.get('amount_total'), 90.0)
        self.assertEqual(created_first.get('promo_code'), 'FIRST10')
        self.assertEqual(created_second.get('promo_code'), 'FIRST10')
        self.assertEqual(created_first.get('discount_amount'), 10.0)
        self.assertEqual(created_second.get('discount_amount'), 10.0)

    def test_orders_post_appends_to_reviewing_order(self):
        from odoo.addons.order_bridge.schemas.responses import OrderCreatedResponse

        key = self._order_bridge_register_device('60011410')
        product_a = self._order_bridge_create_visible_product('Append A OB', 10.0)
        product_b = self._order_bridge_create_visible_product('Append B OB', 7.0)
        auth = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}

        first_client_id = str(uuid.uuid4())
        first = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': first_client_id,
                'lines': [{'product_id': product_a.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(first.status_code, 200, first.text)
        created_first = json.loads(first.text)
        self.assertEqual(set(created_first.keys()), set(OrderCreatedResponse.model_fields.keys()))
        self.assertEqual(created_first.get('store_state'), 'reviewing')
        self.assertEqual(created_first.get('amount_total'), 10.0)

        second_client_id = str(uuid.uuid4())
        second = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': second_client_id,
                'lines': [
                    {'product_id': product_a.id, 'qty': 2},
                    {'product_id': product_b.id, 'qty': 1},
                ],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(second.status_code, 200, second.text)
        created_second = json.loads(second.text)
        self.assertEqual(set(created_second.keys()), set(OrderCreatedResponse.model_fields.keys()))
        self.assertEqual(created_second['id'], created_first['id'])
        self.assertEqual(created_second.get('amount_total'), 10.0 + 20.0 + 7.0)

        order = self.env['sale.order'].browse(created_first['id'])
        self.assertEqual(
            self.env['sale.order'].search_count([
                ('order_bridge_device_id.device_key', '=', key),
                ('order_bridge_origin', '=', 'app'),
            ]),
            1,
        )
        lines_by_product = {
            line.product_id.id: line.product_uom_qty
            for line in order.order_line.filtered(lambda l: not l.display_type and l.product_id)
        }
        self.assertEqual(lines_by_product[product_a.id], 3.0)
        self.assertEqual(lines_by_product[product_b.id], 1.0)

        retry = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': second_client_id,
                'lines': [{'product_id': product_b.id, 'qty': 9}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(retry.status_code, 200, retry.text)
        retry_body = json.loads(retry.text)
        self.assertEqual(retry_body['id'], created_first['id'])
        order.invalidate_recordset()
        self.assertEqual(
            order.order_line.filtered(lambda l: l.product_id == product_b).product_uom_qty,
            1.0,
        )

        order.action_order_bridge_negotiate()
        third = self.url_open(
            '/api/order_bridge/orders',
            data=json.dumps({
                'client_order_id': str(uuid.uuid4()),
                'lines': [{'product_id': product_a.id, 'qty': 1}],
            }),
            headers=auth,
            method='POST',
            timeout=60,
        )
        self.assertEqual(third.status_code, 200, third.text)
        created_third = json.loads(third.text)
        self.assertNotEqual(created_third['id'], created_first['id'])
        self.assertEqual(
            self.env['sale.order'].search_count([
                ('order_bridge_device_id.device_key', '=', key),
                ('order_bridge_origin', '=', 'app'),
            ]),
            2,
        )
