# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.misc import formatLang

from odoo.addons.order_bridge.utils.telegram_client import format_qty_value


@tagged('post_install', '-at_install')
class TestMerchantOrderMarkdown(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.merchant = cls.env['merchant_store.merchant'].create({
            'name': 'Pizzería Central',
            'company_id': cls.company.id,
        })
        cls.partner = cls.env['res.partner'].create({
            'name': 'María Gómez',
            'phone': '+53 5555 9876',
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Calzone',
            'type': 'service',
            'list_price': 10.0,
            'taxes_id': [Command.clear()],
            'merchant_id': cls.merchant.id,
        })

    def _create_merchant_order(self, messaging_fee=0.0, negotiable=False):
        order = self.env['sale.order'].with_context(
            merchant_store_freeze_messaging_fee=True,
        ).create({
            'partner_id': self.partner.id,
            'merchant_id': self.merchant.id,
            'company_id': self.company.id,
            'order_line': [
                Command.create({
                    'product_id': self.product.id,
                    'product_uom_qty': 2,
                    'price_unit': 10.0,
                }),
            ],
        })
        order.with_context(merchant_store_freeze_messaging_fee=True).write({
            'messaging_fee': messaging_fee,
            'messaging_fee_negotiable': negotiable,
        })
        return order

    def test_markdown_with_messaging_fee(self):
        order = self._create_merchant_order(messaging_fee=3.0, negotiable=False)
        text = order._order_bridge_markdown_summary()
        self.assertIn('*Comercio:* Pizzería Central', text)
        self.assertIn('*Cliente:* María Gómez', text)
        self.assertIn('*Teléfono:* +53 5555 9876', text)
        self.assertIn('Calzone x 2 =', text)
        self.assertIn('*Mensajería:*', text)
        self.assertIn('3', text.split('*Mensajería:*', 1)[1].splitlines()[0])
        self.assertIn('*Monto total:*', text)
        self.assertIn('23', text.split('*Monto total:*', 1)[1])
        self.assertNotIn('**', text)

    def test_markdown_with_negotiable_messaging_fee(self):
        order = self._create_merchant_order(messaging_fee=0.0, negotiable=True)
        text = order._order_bridge_markdown_summary()
        self.assertIn('*Mensajería:* A negociar', text)
        self.assertIn('+ envío', text.split('*Monto total:*', 1)[1])

    def test_markdown_without_messaging_fee(self):
        order = self._create_merchant_order(messaging_fee=0.0, negotiable=False)
        text = order._order_bridge_markdown_summary()
        self.assertNotIn('*Mensajería:*', text)
        self.assertIn('*Monto total:*', text)

    def test_markdown_keeps_fractional_qty_and_price_decimals(self):
        product = self.env['product.product'].create({
            'name': 'Queso a granel',
            'type': 'service',
            'list_price': 6.8,
            'taxes_id': [Command.clear()],
            'merchant_id': self.merchant.id,
        })
        order = self.env['sale.order'].with_context(
            merchant_store_freeze_messaging_fee=True,
        ).create({
            'partner_id': self.partner.id,
            'merchant_id': self.merchant.id,
            'company_id': self.company.id,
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
        total = formatLang(
            self.env,
            order.amount_total_with_messaging or 0.0,
            currency_obj=order.currency_id,
        )
        unit_as_int = formatLang(self.env, 6.8, digits=0, grouping=False)

        self.assertEqual(order.order_line.product_uom_qty, 6.8)
        self.assertIn(f'Queso a granel x {qty} =', text)
        self.assertNotIn('Queso a granel x 7 =', text)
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
                formatLang(self.env, order.amount_total_with_messaging or 0.0, digits=0, grouping=False),
            )
