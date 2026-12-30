# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestBiMarginMetrics(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.report_company = cls.env['res.company'].create(
            {
                'name': 'BI Margin Report Co',
            },
        )
        cls.report_partner = cls.env['res.partner'].create(
            {
                'name': 'BI Margin Report Customer',
                'company_id': cls.report_company.id,
            },
        )
        cls.report_product = (
            cls.env['product.product']
            .with_company(cls.report_company)
            .create(
                {
                    'name': 'BI Margin Report Product',
                    'sale_ok': True,
                    'list_price': 100.0,
                    'standard_price': 80.0,
                    'taxes_id': False,
                    'company_id': cls.report_company.id,
                },
            )
        )

    def _create_report_order(self):
        order = (
            self.env['sale.order']
            .with_company(self.report_company)
            .create(
                {
                    'partner_id': self.report_partner.id,
                    'company_id': self.report_company.id,
                    'order_line': [
                        Command.create(
                            {
                                'product_id': self.report_product.id,
                                'product_uom_qty': 1.0,
                                'price_unit': 100.0,
                            },
                        ),
                    ],
                },
            )
        )
        order.action_confirm()
        return order

    def test_product_sale_report_shows_both_percentages(self):
        order = self._create_report_order()
        report = self.env['bi.product.sale.report'].search(
            [
                ('product_id', '=', self.report_product.id),
                ('order_ref', '=', order.name),
            ],
        )
        self.assertEqual(len(report), 1)
        self.assertAlmostEqual(report.margin_pct, 20.0)
        self.assertAlmostEqual(report.markup_pct, 25.0)

    def test_business_health_shows_both_percentages(self):
        order = self._create_report_order()
        today = order.date_order.date()
        health = self.env['bi.business.health'].create(
            {
                'date_from': today,
                'date_to': today,
                'company_id': self.report_company.id,
            },
        )
        health._reload_data()
        self.assertAlmostEqual(health.margin_pct, 20.0)
        self.assertAlmostEqual(health.markup_pct, 25.0)
        line = health.product_line_ids.filtered(
            lambda rec: rec.product_id == self.report_product,
        )
        self.assertEqual(len(line), 1)
        self.assertAlmostEqual(line.margin_pct, 20.0)
        self.assertAlmostEqual(line.markup_pct, 25.0)

    def test_profitability_shows_both_percentages(self):
        order = self._create_report_order()
        sale_day = order.date_order.date()
        report = self.env['bi.profitability.report'].search(
            [
                ('company_id', '=', self.report_company.id),
                ('date', '=', sale_day),
            ],
        )
        self.assertEqual(len(report), 1)
        self.assertAlmostEqual(report.margin_pct, 20.0)
        self.assertAlmostEqual(report.markup_pct, 25.0)

        summary = self.env['bi.profitability.summary'].create(
            {
                'date_from': sale_day,
                'date_to': sale_day,
                'company_id': self.report_company.id,
            },
        )
        summary._reload_data()
        self.assertAlmostEqual(summary.margin_pct, 20.0)
        self.assertAlmostEqual(summary.markup_pct, 25.0)
        self.assertAlmostEqual(summary.line_ids.margin_pct, 20.0)
        self.assertAlmostEqual(summary.line_ids.markup_pct, 25.0)
