# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestBiAnalyticsSecurity(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.salesman = new_test_user(
            cls.env,
            login='bi_test_salesman',
            groups='sales_team.group_sale_salesman',
        )
        cls.bi_user = new_test_user(
            cls.env,
            login='bi_test_user',
            groups='base.group_user,bi_analytics.group_bi_analytics_user',
        )
        cls.bi_manager = new_test_user(
            cls.env,
            login='bi_test_manager',
            groups='base.group_user,bi_analytics.group_bi_analytics_manager',
        )
        cls.category = cls.env['bi.cost.category'].create({
            'name': 'BI Security Test Category',
            'cost_type': 'fixed',
        })
        cls.supply = cls.env['bi.supply'].create({
            'name': 'BI Security Test Supply',
            'unit': 'kg',
        })

    def test_salesman_without_bi_group_has_no_access(self):
        with self.assertRaises(AccessError):
            self.env['bi.other.cost'].with_user(self.salesman).search([])

    def test_bi_user_permissions(self):
        cost = self.env['bi.other.cost'].with_user(self.bi_user).create({
            'name': 'Gasto de prueba',
            'category_id': self.category.id,
            'amount': 50.0,
        })
        self.assertTrue(cost.exists())

        with self.assertRaises(AccessError):
            cost.with_user(self.bi_user).unlink()

        with self.assertRaises(AccessError):
            self.env['bi.supply'].with_user(self.bi_user).create({
                'name': 'Insumo no permitido',
                'unit': 'u',
            })

        with self.assertRaises(AccessError):
            self.env['bi.profitability.report'].with_user(self.bi_user).search([])

    def test_bi_manager_permissions(self):
        health_action = self.env['bi.business.health'].with_user(self.bi_manager).action_open()
        self.assertEqual(health_action['res_model'], 'bi.business.health')
        self.assertTrue(health_action['res_id'])

        summary_action = self.env['bi.profitability.summary'].with_user(self.bi_manager).action_open()
        self.assertEqual(summary_action['res_model'], 'bi.profitability.summary')
        self.assertTrue(summary_action['res_id'])

        cost = self.env['bi.other.cost'].with_user(self.bi_manager).create({
            'name': 'Gasto responsable',
            'category_id': self.category.id,
            'amount': 25.0,
        })
        cost.with_user(self.bi_manager).unlink()
        self.assertFalse(cost.exists())
