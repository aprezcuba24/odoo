# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.misc import formatLang

from odoo.addons.order_bridge.utils.telegram_client import format_qty_value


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

    def test_markdown_keeps_fractional_qty_and_price_decimals(self):
        product = self.env['product.product'].create({
            'name': 'Arroz a granel',
            'type': 'service',
            'list_price': 6.8,
            'taxes_id': [Command.clear()],
        })
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_bridge_origin': 'admin',
            'order_line': [
                Command.create({
                    'product_id': product.id,
                    'product_uom_qty': 6.8,
                    'price_unit': 6.8,
                }),
            ],
        })
        text = order._order_bridge_markdown_summary()
        qty = format_qty_value(self.env, 6.8)
        subtotal = formatLang(self.env, order.order_line.price_subtotal, currency_obj=order.currency_id)
        total = formatLang(self.env, order.amount_total, currency_obj=order.currency_id)
        unit_as_int = formatLang(self.env, 6.8, digits=0, grouping=False)

        self.assertEqual(order.order_line.product_uom_qty, 6.8)
        self.assertIn(f'Arroz a granel x {qty} =', text)
        self.assertNotIn('Arroz a granel x 7 =', text)
        self.assertNotEqual(qty, unit_as_int)
        self.assertIn(subtotal, text)
        self.assertIn(f'*Monto total:* {total}', text)
        if order.currency_id.decimal_places:
            self.assertNotEqual(
                subtotal,
                formatLang(self.env, order.order_line.price_subtotal, digits=0, grouping=False),
            )
            self.assertNotEqual(
                total,
                formatLang(self.env, order.amount_total, digits=0, grouping=False),
            )
