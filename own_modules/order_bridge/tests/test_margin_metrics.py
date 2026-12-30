# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import etree

from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestOrderBridgeMarginMetrics(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('point_of_sale.group_pos_manager')
        cls.partner = cls.env['res.partner'].create({'name': 'Margin Customer'})
        cls.product = cls.env['product.product'].create(
            {
                'name': 'Margin Product',
                'sale_ok': True,
                'available_in_pos': True,
                'list_price': 100.0,
                'standard_price': 80.0,
                'taxes_id': False,
            },
        )
        cls.zero_cost_product = cls.env['product.product'].create(
            {
                'name': 'Margin Zero Cost',
                'sale_ok': True,
                'list_price': 100.0,
                'standard_price': 0.0,
                'taxes_id': False,
            },
        )
        cls.pos_payment_method = cls.env['pos.payment.method'].create(
            {
                'name': 'Margin Bank',
                'receivable_account_id': cls.env.company.account_default_pos_receivable_account_id.id,
                'journal_id': cls.env['account.journal']
                .create(
                    {
                        'name': 'Margin Bank',
                        'code': 'MRGB',
                        'type': 'bank',
                        'company_id': cls.env.company.id,
                    },
                )
                .id,
            },
        )
        cls.pos_config = cls.env['pos.config'].create(
            {
                'name': 'Margin POS',
                'payment_method_ids': [Command.set(cls.pos_payment_method.ids)],
            },
        )

    def _create_sale_order(self, product, qty, price_unit):
        return self.env['sale.order'].create(
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create(
                        {
                            'product_id': product.id,
                            'product_uom_qty': qty,
                            'price_unit': price_unit,
                        },
                    ),
                ],
            },
        )

    def _create_paid_pos_order(self, qty, price_unit, total_cost):
        if not self.pos_config.current_session_id:
            self.pos_config.open_ui()
        price_subtotal = price_unit * qty
        order = self.env['pos.order'].create(
            {
                'company_id': self.env.company.id,
                'session_id': self.pos_config.current_session_id.id,
                'amount_total': price_subtotal,
                'amount_tax': 0.0,
                'amount_paid': 0.0,
                'amount_return': 0.0,
                'lines': [
                    Command.create(
                        {
                            'product_id': self.product.id,
                            'qty': qty,
                            'price_unit': price_unit,
                            'price_subtotal': price_subtotal,
                            'price_subtotal_incl': price_subtotal,
                            'total_cost': total_cost,
                            'is_total_cost_computed': True,
                        },
                    ),
                ],
            },
        )
        payment_context = {'active_ids': order.ids, 'active_id': order.id}
        payment = (
            self.env['pos.make.payment']
            .with_context(**payment_context)
            .create(
                {
                    'payment_method_id': self.pos_payment_method.id,
                    'amount': price_subtotal,
                },
            )
        )
        payment.with_context(**payment_context).check()
        return order

    def test_product_keeps_gross_margin_and_adds_markup(self):
        self.assertAlmostEqual(self.product.margin_percent, 0.20)
        self.assertTrue(self.product.margin_percent_defined)
        self.assertAlmostEqual(self.product.markup_percent, 0.25)
        self.assertTrue(self.product.markup_percent_defined)
        template = self.product.product_tmpl_id
        self.assertAlmostEqual(template.margin_percent, 0.20)
        self.assertTrue(template.margin_percent_defined)
        self.assertAlmostEqual(template.markup_percent, 0.25)
        self.assertTrue(template.markup_percent_defined)

    def test_product_zero_cost_hides_markup(self):
        self.assertAlmostEqual(self.zero_cost_product.margin_percent, 1.0)
        self.assertTrue(self.zero_cost_product.margin_percent_defined)
        self.assertFalse(self.zero_cost_product.markup_percent_defined)
        self.assertAlmostEqual(self.zero_cost_product.markup_percent, 0.0)
        template = self.zero_cost_product.product_tmpl_id
        self.assertAlmostEqual(template.margin_percent, 1.0)
        self.assertFalse(template.markup_percent_defined)
        self.assertAlmostEqual(template.markup_percent, 0.0)

    def test_product_form_shows_margin_fields_on_general_information(self):
        for model in ('product.template', 'product.product'):
            arch = self.env[model].get_view(view_type='form')['arch']
            page = etree.fromstring(arch).xpath("//page[@name='general_information']")
            self.assertTrue(page, model)
            margin = page[0].xpath(".//field[@name='margin_percent']")
            markup = page[0].xpath(".//field[@name='markup_percent']")
            self.assertTrue(margin, model)
            self.assertTrue(markup, model)
            self.assertNotIn('product_variant_count', margin[0].get('invisible') or '')
            self.assertNotIn('product_variant_count', markup[0].get('invisible') or '')
        easy = self.env.ref('product.product_variant_easy_edit_view')
        easy_arch = self.env['product.product'].get_view(
            view_id=easy.id,
            view_type='form',
        )['arch']
        pricing = etree.fromstring(easy_arch).xpath("//group[@name='pricing']")
        self.assertTrue(pricing)
        self.assertTrue(pricing[0].xpath(".//field[@name='margin_percent']"))
        self.assertTrue(pricing[0].xpath(".//field[@name='markup_percent']"))

    def test_multi_variant_template_uses_variant_costs(self):
        template = self.env['product.template'].create(
            {
                'name': 'Margin Multi Variant',
                'sale_ok': True,
                'list_price': 100.0,
                'taxes_id': False,
            },
        )
        attribute = self.env['product.attribute'].create(
            {
                'name': 'Margin Size',
                'value_ids': [
                    Command.create({'name': 'Small'}),
                    Command.create({'name': 'Large'}),
                ],
            },
        )
        template.write(
            {
                'attribute_line_ids': [
                    Command.create(
                        {
                            'attribute_id': attribute.id,
                            'value_ids': [Command.set(attribute.value_ids.ids)],
                        },
                    ),
                ],
            },
        )
        variants = template.product_variant_ids
        self.assertEqual(len(variants), 2)
        variants[0].standard_price = 80.0
        variants[1].standard_price = 40.0
        template.invalidate_recordset(['margin_percent', 'markup_percent', 'standard_price'])
        self.assertFalse(template.standard_price)
        self.assertTrue(template.margin_percent_defined)
        self.assertTrue(template.markup_percent_defined)
        self.assertAlmostEqual(template.margin_percent, 0.40)
        self.assertAlmostEqual(template.markup_percent, 40.0 / 60.0)

    def test_sale_order_keeps_gross_margin_and_adds_markup(self):
        order = self._create_sale_order(self.product, 1.0, 100.0)
        line = order.order_line
        self.assertAlmostEqual(line.margin, 20.0)
        self.assertAlmostEqual(line.margin_percent, 0.20)
        self.assertTrue(line.markup_percent_defined)
        self.assertAlmostEqual(line.markup_percent, 0.25)
        self.assertAlmostEqual(order.margin, 20.0)
        self.assertAlmostEqual(order.margin_percent, 0.20)
        self.assertTrue(order.markup_percent_defined)
        self.assertAlmostEqual(order.markup_percent, 0.25)

    def test_sale_order_zero_cost_hides_markup(self):
        order = self._create_sale_order(self.zero_cost_product, 1.0, 100.0)
        line = order.order_line
        self.assertAlmostEqual(line.margin_percent, 1.0)
        self.assertFalse(line.markup_percent_defined)
        self.assertAlmostEqual(line.markup_percent, 0.0)
        self.assertFalse(order.markup_percent_defined)
        self.assertAlmostEqual(order.markup_percent, 0.0)

    def test_pos_order_keeps_gross_margin_and_adds_markup(self):
        order = self._create_paid_pos_order(1.0, 100.0, 80.0)
        line = order.lines
        self.assertAlmostEqual(line.margin, 20.0)
        self.assertAlmostEqual(line.margin_percent, 0.20)
        self.assertTrue(line.markup_percent_defined)
        self.assertAlmostEqual(line.markup_percent, 0.25)
        self.assertAlmostEqual(order.margin, 20.0)
        self.assertAlmostEqual(order.margin_percent, 0.20)
        self.assertTrue(order.markup_percent_defined)
        self.assertAlmostEqual(order.markup_percent, 0.25)

    def test_pos_order_zero_cost_hides_markup(self):
        order = self._create_paid_pos_order(1.0, 100.0, 0.0)
        self.assertFalse(order.lines.markup_percent_defined)
        self.assertAlmostEqual(order.lines.markup_percent, 0.0)
        self.assertFalse(order.markup_percent_defined)
        self.assertAlmostEqual(order.markup_percent, 0.0)
