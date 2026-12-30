# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompetitorWatchComparison(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        Currency = cls.env['res.currency'].with_context(active_test=False)
        cls.currency_cup = Currency.search([('name', '=', 'CUP')], limit=1)
        if not cls.currency_cup:
            cls.currency_cup = Currency.create({
                'name': 'CUP',
                'symbol': '$',
                'rounding': 0.01,
                'active': True,
            })
        elif not cls.currency_cup.active:
            cls.currency_cup.active = True
        cls.currency_usd = Currency.search([('name', '=', 'USD')], limit=1)
        if not cls.currency_usd:
            cls.currency_usd = cls.env.ref('base.USD')
        if not cls.currency_usd.active:
            cls.currency_usd.active = True
        cls.company_a = Company.create({
            'name': 'Competitor Cmp Co A',
            'currency_id': cls.currency_cup.id,
        })
        cls.company_b = Company.create({
            'name': 'Competitor Cmp Co B',
            'currency_id': cls.currency_cup.id,
        })
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('competitor_watch.group_competitor_watch_user')
        group_base = cls.env.ref('base.group_user')
        cls.user_a = Users.create({
            'name': 'Competitor Cmp User A',
            'login': 'competitor_cmp_user_a',
            'password': 'competitor_cmp_user_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_b = Users.create({
            'name': 'Competitor Cmp User B',
            'login': 'competitor_cmp_user_b',
            'password': 'competitor_cmp_user_b',
            'company_id': cls.company_b.id,
            'company_ids': [Command.set([cls.company_b.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.site_a = cls.env['competitor_watch.site'].create({
            'name': 'Fixture Cmp Store A',
            'url': 'https://fixture-cmp-a.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': cls.company_a.id,
        })
        cls.product_price = cls.env['product.product'].with_company(cls.company_a).create({
            'name': 'Producto margen intacto cmp',
            'list_price': 12.0,
            'standard_price': 5.0,
            'company_id': cls.company_a.id,
        })
        cls.product_list_price = cls.product_price.list_price
        cls.product_standard_price = cls.product_price.with_company(cls.company_a).standard_price

    def _launch(self, site=None, user=None):
        site = site or self.site_a
        user = user or self.user_a
        site = site.with_user(user).with_company(user.company_id)
        action = site.action_launch()
        return self.env['competitor_watch.report'].browse(action['res_id'])

    def _offer(self, report, external_id):
        return report.offer_ids.filtered(lambda o: o.external_id == external_id)

    def _create_arroz(self, list_price=2.0, standard_price=0.8, **extra):
        vals = {
            'name': 'Arroz propio cmp',
            'barcode': '8500000000017',
            'list_price': list_price,
            'standard_price': standard_price,
            'company_id': self.company_a.id,
            **extra,
        }
        return self.env['product.product'].with_company(self.company_a).create(vals)

    def test_confirm_freezes_prices_and_margins(self):
        product = self._create_arroz(list_price=2.0, standard_price=0.8)
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertEqual(arroz.match_state, 'suggested')
        self.assertFalse(arroz.equivalence_id.margin_percent_defined)
        arroz.action_confirm_equivalence()
        eq = arroz.equivalence_id
        self.assertEqual(eq.state, 'confirmed')
        self.assertAlmostEqual(eq.own_price, 2.0)
        self.assertAlmostEqual(eq.own_cost, 0.8)
        self.assertEqual(eq.own_currency, 'CUP')
        self.assertTrue(eq.margin_percent_defined)
        self.assertAlmostEqual(eq.margin_percent, (2.0 - 0.8) / 2.0, places=4)
        self.assertTrue(eq.markup_percent_defined)
        self.assertAlmostEqual(eq.markup_percent, (2.0 - 0.8) / 0.8, places=4)
        self.assertTrue(eq.competitor_margin_defined)
        self.assertAlmostEqual(eq.competitor_margin_percent, (1.50 - 0.8) / 1.50, places=4)
        self.assertTrue(eq.competitor_markup_defined)
        self.assertAlmostEqual(eq.competitor_markup_percent, (1.50 - 0.8) / 0.8, places=4)

        product.write({'list_price': 9.0, 'standard_price': 4.0})
        product.invalidate_recordset()
        eq.invalidate_recordset()
        self.assertAlmostEqual(eq.own_price, 2.0)
        self.assertAlmostEqual(eq.own_cost, 0.8)
        self.assertAlmostEqual(eq.margin_percent, (2.0 - 0.8) / 2.0, places=4)
        self.assertAlmostEqual(eq.markup_percent, (2.0 - 0.8) / 0.8, places=4)
        self.assertAlmostEqual(eq.competitor_margin_percent, (1.50 - 0.8) / 1.50, places=4)
        self.assertAlmostEqual(eq.competitor_markup_percent, (1.50 - 0.8) / 0.8, places=4)

    def test_second_run_freezes_new_numbers_leaves_first(self):
        product = self._create_arroz(list_price=2.0, standard_price=0.8)
        report1 = self._launch()
        arroz1 = self._offer(report1, 'fix-arroz')
        arroz1.action_confirm_equivalence()
        eq1 = arroz1.equivalence_id
        frozen_price = eq1.own_price
        frozen_cost = eq1.own_cost
        frozen_margin = eq1.margin_percent
        frozen_markup = eq1.markup_percent
        frozen_comp_margin = eq1.competitor_margin_percent
        frozen_comp_markup = eq1.competitor_markup_percent

        product.write({'list_price': 3.0, 'standard_price': 1.0})
        report2 = self._launch()
        arroz2 = self._offer(report2, 'fix-arroz')
        self.assertEqual(arroz2.match_state, 'confirmed')
        self.assertEqual(arroz2.match_reason, 'reused')
        eq2 = arroz2.equivalence_id
        self.assertAlmostEqual(eq2.own_price, 3.0)
        self.assertAlmostEqual(eq2.own_cost, 1.0)
        self.assertTrue(eq2.margin_percent_defined)
        self.assertAlmostEqual(eq2.margin_percent, (3.0 - 1.0) / 3.0, places=4)
        self.assertTrue(eq2.markup_percent_defined)
        self.assertAlmostEqual(eq2.markup_percent, (3.0 - 1.0) / 1.0, places=4)
        self.assertTrue(eq2.competitor_margin_defined)
        self.assertAlmostEqual(eq2.competitor_margin_percent, (1.50 - 1.0) / 1.50, places=4)
        self.assertTrue(eq2.competitor_markup_defined)
        self.assertAlmostEqual(eq2.competitor_markup_percent, (1.50 - 1.0) / 1.0, places=4)

        eq1.invalidate_recordset()
        self.assertAlmostEqual(eq1.own_price, frozen_price)
        self.assertAlmostEqual(eq1.own_cost, frozen_cost)
        self.assertAlmostEqual(eq1.margin_percent, frozen_margin)
        self.assertAlmostEqual(eq1.markup_percent, frozen_markup)
        self.assertAlmostEqual(eq1.competitor_margin_percent, frozen_comp_margin)
        self.assertAlmostEqual(eq1.competitor_markup_percent, frozen_comp_markup)

    def test_zero_cost_does_not_define_margins(self):
        product = self._create_arroz(list_price=2.0, standard_price=0.0)
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        eq = arroz.equivalence_id
        self.assertAlmostEqual(eq.own_price, 2.0)
        self.assertAlmostEqual(eq.own_cost, 0.0)
        self.assertFalse(eq.margin_percent_defined)
        self.assertFalse(eq.markup_percent_defined)
        self.assertFalse(eq.competitor_margin_defined)
        self.assertFalse(eq.competitor_markup_defined)
        self.assertNotAlmostEqual(eq.margin_percent, 1.0)
        self.assertNotAlmostEqual(eq.competitor_margin_percent, 1.0)

    def test_different_currency_skips_competitor_margin(self):
        # Root company: currency_id is writable. Use a company whose currency
        # is not CUP so offer.currency (CUP) and own_currency differ.
        company_usd = self.env['res.company'].create({
            'name': 'Competitor Cmp Co USD',
            'currency_id': self.currency_usd.id,
        })
        user_usd = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Competitor Cmp User USD',
            'login': 'competitor_cmp_user_usd',
            'password': 'competitor_cmp_user_usd',
            'company_id': company_usd.id,
            'company_ids': [Command.set([company_usd.id])],
            'group_ids': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('competitor_watch.group_competitor_watch_user').id,
            ])],
        })
        site_usd = self.env['competitor_watch.site'].create({
            'name': 'Fixture Cmp Store USD',
            'url': 'https://fixture-cmp-usd.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': company_usd.id,
        })
        product = self.env['product.product'].with_company(company_usd).create({
            'name': 'Arroz propio usd',
            'barcode': '8500000000017',
            'list_price': 2.0,
            'standard_price': 0.8,
            'company_id': company_usd.id,
        })
        report = self._launch(site=site_usd, user=user_usd)
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        eq = arroz.equivalence_id
        self.assertEqual(eq.own_currency, 'USD')
        self.assertEqual(arroz.currency, 'CUP')
        self.assertAlmostEqual(eq.own_price, 2.0)
        self.assertAlmostEqual(eq.own_cost, 0.8)
        self.assertTrue(eq.margin_percent_defined)
        self.assertAlmostEqual(eq.margin_percent, (2.0 - 0.8) / 2.0, places=4)
        self.assertTrue(eq.markup_percent_defined)
        self.assertAlmostEqual(eq.markup_percent, (2.0 - 0.8) / 0.8, places=4)
        self.assertFalse(eq.competitor_margin_defined)
        self.assertFalse(eq.competitor_markup_defined)
        self.assertEqual(product.list_price, 2.0)

    def test_suggested_does_not_freeze(self):
        self._create_arroz(list_price=2.0, standard_price=0.8)
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertEqual(arroz.match_state, 'suggested')
        eq = arroz.equivalence_id
        self.assertAlmostEqual(eq.own_price, 0.0)
        self.assertFalse(eq.margin_percent_defined)
        self.assertFalse(eq.markup_percent_defined)
        self.assertFalse(eq.competitor_margin_defined)
        self.assertFalse(eq.competitor_markup_defined)

    def test_reject_clears_comparison(self):
        self._create_arroz(list_price=2.0, standard_price=0.8)
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        self.assertTrue(arroz.equivalence_id.margin_percent_defined)
        arroz.action_reject_equivalence()
        eq = arroz.equivalence_id
        self.assertEqual(eq.state, 'rejected')
        self.assertAlmostEqual(eq.own_price, 0.0)
        self.assertAlmostEqual(eq.own_cost, 0.0)
        self.assertFalse(eq.own_currency)
        self.assertFalse(eq.margin_percent_defined)
        self.assertFalse(eq.markup_percent_defined)
        self.assertFalse(eq.competitor_margin_defined)
        self.assertFalse(eq.competitor_markup_defined)

    def test_change_product_clears_and_reconfirm_freezes_new(self):
        product = self._create_arroz(list_price=2.0, standard_price=0.8)
        other = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Otro arroz cmp',
            'list_price': 4.0,
            'standard_price': 1.5,
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        self.assertAlmostEqual(arroz.equivalence_id.own_price, 2.0)

        arroz.product_id = other
        eq = arroz.equivalence_id
        self.assertEqual(eq.state, 'suggested')
        self.assertAlmostEqual(eq.own_price, 0.0)
        self.assertFalse(eq.margin_percent_defined)
        self.assertFalse(eq.markup_percent_defined)

        arroz.action_confirm_equivalence()
        self.assertEqual(eq.state, 'confirmed')
        self.assertAlmostEqual(eq.own_price, 4.0)
        self.assertAlmostEqual(eq.own_cost, 1.5)
        self.assertTrue(eq.margin_percent_defined)
        self.assertAlmostEqual(eq.margin_percent, (4.0 - 1.5) / 4.0, places=4)
        self.assertTrue(eq.markup_percent_defined)
        self.assertAlmostEqual(eq.markup_percent, (4.0 - 1.5) / 1.5, places=4)
        self.assertTrue(eq.competitor_margin_defined)
        self.assertAlmostEqual(eq.competitor_margin_percent, (1.50 - 1.5) / 1.50, places=4)
        self.assertTrue(eq.competitor_markup_defined)
        self.assertAlmostEqual(eq.competitor_markup_percent, (1.50 - 1.5) / 1.5, places=4)
        self.assertEqual(eq.product_id, other)
        self.assertEqual(product.list_price, 2.0)

    def test_reconfirm_does_not_refresh(self):
        product = self._create_arroz(list_price=2.0, standard_price=0.8)
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        eq = arroz.equivalence_id
        product.write({'list_price': 9.0, 'standard_price': 4.0})
        arroz.action_confirm_equivalence()
        eq.invalidate_recordset()
        self.assertAlmostEqual(eq.own_price, 2.0)
        self.assertAlmostEqual(eq.own_cost, 0.8)

    def test_prices_unchanged_and_company_isolation(self):
        self._create_arroz(list_price=2.0, standard_price=0.8)
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        self.product_price.invalidate_recordset()
        self.assertAlmostEqual(self.product_price.list_price, self.product_list_price)
        self.assertAlmostEqual(
            self.product_price.with_company(self.company_a).standard_price,
            self.product_standard_price,
        )

        Equivalence = self.env['competitor_watch.equivalence']
        eqs_a = Equivalence.with_user(self.user_a).with_company(self.company_a).search([
            ('offer_id.report_id', '=', report.id),
        ])
        self.assertTrue(eqs_a)
        with self.assertRaises(AccessError):
            Equivalence.with_user(self.user_b).with_company(self.company_b).browse(
                eqs_a.ids
            ).read(['own_price'])
