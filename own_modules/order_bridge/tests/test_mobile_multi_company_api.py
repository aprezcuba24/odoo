# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""HTTP isolation for the messenger APK across companies."""

import json

from odoo.fields import Command
from odoo.tests.common import HttpCase, tagged

from odoo.addons.order_bridge.utils.constant import STATE_READY_FOR_DELIVERY


@tagged('post_install', '-at_install')
class TestMobileMultiCompanyApi(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('es_ES')

    def _create_company(self, name, slug):
        return self.env['res.company'].create({
            'name': name,
            'order_bridge_slug': slug,
        })

    def _create_messenger(self, company, name):
        return self.env['order_bridge.messenger'].create({
            'name': name,
            'company_id': company.id,
            'module_delivery': True,
            'module_payments': True,
        })

    def _create_ready_order(self, company, messenger, *, phone, product_name):
        partner = self.env['res.partner'].with_company(company).create({
            'name': f'Cliente {phone}',
            'phone': phone,
            'company_id': company.id,
        })
        product = self.env['product.product'].with_company(company).create({
            'name': product_name,
            'sale_ok': True,
            'type': 'service',
            'list_price': 40.0,
            'company_id': company.id,
            'taxes_id': [Command.clear()],
        })
        order = self.env['sale.order'].with_company(company).create({
            'partner_id': partner.id,
            'company_id': company.id,
            'order_bridge_origin': 'app',
            'order_bridge_messenger_id': messenger.id,
            'order_line': [
                Command.create({
                    'product_id': product.id,
                    'product_uom_qty': 1,
                    'price_unit': 40.0,
                    'tax_ids': [Command.clear()],
                }),
            ],
        })
        order.write({'order_bridge_store_state': STATE_READY_FOR_DELIVERY})
        return order

    def _auth_headers(self, messenger, *, json_body=False):
        headers = {
            'Accept': 'application/json',
            'X-Api-Key': messenger.api_key,
        }
        if json_body:
            headers['Content-Type'] = 'application/json'
        return headers

    def _deactivate(self, *records):
        for record in records:
            if record:
                record.active = False

    def test_deliveries_isolated_by_messenger_company(self):
        company_a = self._create_company('Mobile Co A', 'mobile-co-a')
        company_b = self._create_company('Mobile Co B', 'mobile-co-b')
        messenger_a = self._create_messenger(company_a, 'Mensajero A')
        messenger_b = self._create_messenger(company_b, 'Mensajero B')
        try:
            order_a = self._create_ready_order(
                company_a, messenger_a, phone='+53555100001', product_name='Prod A',
            )
            order_b = self._create_ready_order(
                company_b, messenger_b, phone='+53555100002', product_name='Prod B',
            )

            res_a = self.url_open(
                '/api/mobile/v1/deliveries',
                headers=self._auth_headers(messenger_a),
                timeout=60,
            )
            self.assertEqual(res_a.status_code, 200, res_a.text)
            ids_a = {item['identifier'] for item in json.loads(res_a.text)}
            self.assertIn(str(order_a.id), ids_a)
            self.assertNotIn(str(order_b.id), ids_a)

            res_b = self.url_open(
                '/api/mobile/v1/deliveries',
                headers=self._auth_headers(messenger_b),
                timeout=60,
            )
            self.assertEqual(res_b.status_code, 200, res_b.text)
            ids_b = {item['identifier'] for item in json.loads(res_b.text)}
            self.assertIn(str(order_b.id), ids_b)
            self.assertNotIn(str(order_a.id), ids_b)

            delivered = self.url_open(
                f'/api/mobile/v1/deliveries/{order_b.id}/delivered',
                data=json.dumps({'deviceTimestamp': '2026-11-26T15:30:00.000Z'}),
                headers=self._auth_headers(messenger_a, json_body=True),
                timeout=60,
            )
            self.assertEqual(delivered.status_code, 404, delivered.text)
            self.assertEqual(json.loads(delivered.text), {'error': 'not_found'})

            note = self.url_open(
                f'/api/mobile/v1/deliveries/{order_b.id}/notes',
                data=json.dumps({'note': 'No debe cruzar compañías'}),
                headers=self._auth_headers(messenger_a, json_body=True),
                timeout=60,
            )
            self.assertEqual(note.status_code, 404, note.text)
            self.assertEqual(json.loads(note.text), {'error': 'not_found'})
        finally:
            self._deactivate(messenger_a, messenger_b, company_a, company_b)

    def test_same_transfer_code_allowed_in_two_companies(self):
        company_a = self._create_company('Mobile Pay Co A', 'mobile-pay-co-a')
        company_b = self._create_company('Mobile Pay Co B', 'mobile-pay-co-b')
        messenger_a = self._create_messenger(company_a, 'Mensajero pagos A')
        messenger_b = self._create_messenger(company_b, 'Mensajero pagos B')
        code = 'MM-SHARED-CODE'
        try:
            res_a = self.url_open(
                '/api/mobile/v1/payments',
                data=json.dumps({
                    'phone': '53555100011',
                    'amount': 25,
                    'code': code,
                }),
                headers=self._auth_headers(messenger_a, json_body=True),
                timeout=60,
            )
            self.assertEqual(res_a.status_code, 200, res_a.text)
            self.assertEqual(json.loads(res_a.text).get('result'), 'processed')

            res_b = self.url_open(
                '/api/mobile/v1/payments',
                data=json.dumps({
                    'phone': '53555100012',
                    'amount': 30,
                    'code': code,
                }),
                headers=self._auth_headers(messenger_b, json_body=True),
                timeout=60,
            )
            self.assertEqual(res_b.status_code, 200, res_b.text)
            self.assertEqual(json.loads(res_b.text).get('result'), 'processed')

            transfers = self.env['order_bridge.transfer'].sudo().search([
                ('transfer_type', '=', 'mobile'),
                ('code', '=', code),
            ])
            self.assertEqual(len(transfers), 2)
            self.assertEqual(
                set(transfers.mapped('company_id')),
                {company_a, company_b},
            )
            transfer_a = transfers.filtered(lambda t: t.company_id == company_a)
            transfer_b = transfers.filtered(lambda t: t.company_id == company_b)
            self.assertEqual(transfer_a.messenger_id, messenger_a)
            self.assertEqual(transfer_b.messenger_id, messenger_b)
            self.assertEqual(transfer_a.amount, 25.0)
            self.assertEqual(transfer_b.amount, 30.0)
        finally:
            self._deactivate(messenger_a, messenger_b, company_a, company_b)
