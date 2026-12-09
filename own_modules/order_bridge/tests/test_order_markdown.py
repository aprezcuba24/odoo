# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestOrderBridgeOrderMarkdown(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env['res.partner'].create({
            'name': 'Juan Pérez',
            'phone': '+53 5555 0000',
        })
        cls.product_pizza = cls.env['product.product'].create({
            'name': 'Pizza familiar',
            'type': 'service',
            'list_price': 10.0,
        })
        cls.product_soda = cls.env['product.product'].create({
            'name': 'Refresco',
            'type': 'service',
            'list_price': 2.0,
        })

    def test_markdown_summary_and_client_action(self):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_bridge_origin': 'admin',
            'order_line': [
                Command.create({
                    'product_id': self.product_pizza.id,
                    'product_uom_qty': 2,
                    'price_unit': 10.0,
                }),
                Command.create({
                    'product_id': self.product_soda.id,
                    'product_uom_qty': 1,
                    'price_unit': 2.0,
                }),
            ],
        })
        snap = self.env['order_bridge.order_address_snapshot'].create({
            'sale_order_id': order.id,
            'phone': '+53 5555 1234',
        })
        order.order_bridge_snapshot_address_id = snap

        action = order.action_order_bridge_copy_markdown()
        self.assertEqual(action['type'], 'ir.actions.client')
        self.assertEqual(action['tag'], 'order_bridge.copy_to_clipboard')

        text = action['params']['text']
        self.assertIn(f'*Pedido:* {order.name}', text)
        self.assertIn('*Cliente:* Juan Pérez', text)
        self.assertIn('*Teléfono:* +53 5555 1234', text)
        self.assertIn('Pizza familiar x 2 =', text)
        self.assertIn('Refresco x 1 =', text)
        self.assertIn('*Monto total:*', text)
        self.assertNotIn('*Mensajería:*', text)
        self.assertNotIn('**', text)
