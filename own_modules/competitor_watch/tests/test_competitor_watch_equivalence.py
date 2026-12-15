# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompetitorWatchEquivalence(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({'name': 'Competitor Eq Co A'})
        cls.company_b = Company.create({'name': 'Competitor Eq Co B'})
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('competitor_watch.group_competitor_watch_user')
        group_base = cls.env.ref('base.group_user')
        cls.user_a = Users.create({
            'name': 'Competitor Eq User A',
            'login': 'competitor_eq_user_a',
            'password': 'competitor_eq_user_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_b = Users.create({
            'name': 'Competitor Eq User B',
            'login': 'competitor_eq_user_b',
            'password': 'competitor_eq_user_b',
            'company_id': cls.company_b.id,
            'company_ids': [Command.set([cls.company_b.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.site_a = cls.env['competitor_watch.site'].create({
            'name': 'Fixture Eq Store A',
            'url': 'https://fixture-eq-a.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': cls.company_a.id,
        })
        cls.product_price = cls.env['product.product'].with_company(cls.company_a).create({
            'name': 'Producto margen intacto',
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

    def test_barcode_unique_suggests_not_confirms(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz propio',
            'barcode': '8500000000017',
            'list_price': 2.0,
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertTrue(arroz.equivalence_id)
        self.assertEqual(arroz.match_state, 'suggested')
        self.assertEqual(arroz.match_reason, 'barcode')
        self.assertEqual(arroz.product_id, product)
        self.assertNotEqual(arroz.match_state, 'confirmed')

    def test_default_code_match_when_no_barcode_hit(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Ref arroz',
            'default_code': '8500000000017',
            'list_price': 2.0,
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertEqual(arroz.match_state, 'suggested')
        self.assertEqual(arroz.match_reason, 'default_code')
        self.assertEqual(arroz.product_id, product)

    def test_duplicate_default_code_creates_no_equivalence(self):
        self.env['product.product'].with_company(self.company_a).create({
            'name': 'Ref A',
            'default_code': '8500000000017',
            'company_id': self.company_a.id,
        })
        self.env['product.product'].with_company(self.company_a).create({
            'name': 'Ref B',
            'default_code': '8500000000017',
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertFalse(arroz.equivalence_id)
        self.assertFalse(arroz.match_state)

    def test_name_unique_suggests(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Aceite 1 L premium',
            'list_price': 4.0,
            'company_id': self.company_a.id,
        })
        report = self._launch()
        aceite = self._offer(report, 'fix-aceite')
        self.assertEqual(aceite.match_state, 'suggested')
        self.assertEqual(aceite.match_reason, 'name')
        self.assertEqual(aceite.product_id, product)
        self.assertNotEqual(aceite.match_state, 'confirmed')

    def test_name_ambiguous_creates_no_equivalence(self):
        self.env['product.product'].with_company(self.company_a).create({
            'name': 'Aceite 1 L marca A',
            'company_id': self.company_a.id,
        })
        self.env['product.product'].with_company(self.company_a).create({
            'name': 'Aceite 1 L marca B',
            'company_id': self.company_a.id,
        })
        report = self._launch()
        aceite = self._offer(report, 'fix-aceite')
        self.assertFalse(aceite.equivalence_id)

    def test_confirm_and_reject(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz propio',
            'barcode': '8500000000017',
            'company_id': self.company_a.id,
        })
        aceite_product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Aceite 1 L',
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        self.assertEqual(arroz.match_state, 'confirmed')
        self.assertEqual(arroz.match_reason, 'barcode')
        self.assertEqual(arroz.product_id, product)

        aceite = self._offer(report, 'fix-aceite')
        self.assertEqual(aceite.product_id, aceite_product)
        self.assertEqual(aceite.match_state, 'suggested')
        aceite.action_reject_equivalence()
        self.assertEqual(aceite.match_state, 'rejected')

    def test_confirm_without_product_raises(self):
        report = self._launch()
        aceite = self._offer(report, 'fix-aceite')
        self.assertFalse(aceite.equivalence_id)
        with self.assertRaises(UserError):
            aceite.action_confirm_equivalence()

    def test_confirm_manual_reason_when_product_changed(self):
        suggested = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz propio',
            'barcode': '8500000000017',
            'company_id': self.company_a.id,
        })
        other = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Otro arroz',
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertEqual(arroz.product_id, suggested)
        arroz.product_id = other
        arroz.action_confirm_equivalence()
        self.assertEqual(arroz.match_state, 'confirmed')
        self.assertEqual(arroz.match_reason, 'manual')
        self.assertEqual(arroz.product_id, other)

    def test_confirm_rejects_non_saleable(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz no venta',
            'barcode': '8500000000017',
            'sale_ok': False,
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        # Not suggested because not sale_ok; set manually then confirm must fail
        self.assertFalse(arroz.equivalence_id)
        eq = self.env['competitor_watch.equivalence'].create({
            'offer_id': arroz.id,
            'company_id': self.company_a.id,
            'product_id': product.id,
            'state': 'suggested',
            'reason': 'manual',
        })
        arroz.equivalence_id = eq
        with self.assertRaises(UserError):
            arroz.action_confirm_equivalence()

    def test_confirm_rejects_other_company_product(self):
        product_b = self.env['product.product'].with_company(self.company_b).create({
            'name': 'Arroz otra co',
            'company_id': self.company_b.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        eq = self.env['competitor_watch.equivalence'].create({
            'offer_id': arroz.id,
            'company_id': self.company_a.id,
            'product_id': product_b.id,
            'state': 'suggested',
            'reason': 'manual',
        })
        arroz.equivalence_id = eq
        with self.assertRaises(UserError):
            arroz.action_confirm_equivalence()

    def test_confirm_rejects_merchant_product_when_field_exists(self):
        if 'merchant_id' not in self.env['product.template']._fields:
            self.skipTest('merchant_store not installed')
        Merchant = self.env['merchant_store.merchant']
        merchant = Merchant.create({
            'name': 'Merchant Eq Test',
            'company_id': self.company_a.id,
        })
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz merchant',
            'barcode': '8500000000017',
            'company_id': self.company_a.id,
            'merchant_id': merchant.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        self.assertFalse(arroz.equivalence_id)
        eq = self.env['competitor_watch.equivalence'].create({
            'offer_id': arroz.id,
            'company_id': self.company_a.id,
            'product_id': product.id,
            'state': 'suggested',
            'reason': 'manual',
        })
        arroz.equivalence_id = eq
        with self.assertRaises(UserError):
            arroz.action_confirm_equivalence()

    def test_second_run_reuses_confirmation(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz propio',
            'barcode': '8500000000017',
            'company_id': self.company_a.id,
        })
        report1 = self._launch()
        arroz1 = self._offer(report1, 'fix-arroz')
        arroz1.action_confirm_equivalence()
        eq1_id = arroz1.equivalence_id.id
        self.assertEqual(arroz1.match_state, 'confirmed')

        report2 = self._launch()
        self.assertNotEqual(report1.id, report2.id)
        arroz2 = self._offer(report2, 'fix-arroz')
        self.assertEqual(arroz2.match_state, 'confirmed')
        self.assertEqual(arroz2.match_reason, 'reused')
        self.assertEqual(arroz2.product_id, product)
        arroz1_again = self._offer(report1, 'fix-arroz')
        self.assertEqual(arroz1_again.equivalence_id.id, eq1_id)
        self.assertEqual(arroz1_again.match_reason, 'barcode')

    def test_changing_confirmed_product_demotes_to_suggested(self):
        product = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz propio',
            'barcode': '8500000000017',
            'company_id': self.company_a.id,
        })
        other = self.env['product.product'].with_company(self.company_a).create({
            'name': 'Otro',
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        self.assertEqual(arroz.match_state, 'confirmed')
        arroz.product_id = other
        self.assertEqual(arroz.match_state, 'suggested')
        self.assertEqual(arroz.product_id, other)

    def test_prices_unchanged_and_company_isolation(self):
        self.env['product.product'].with_company(self.company_a).create({
            'name': 'Arroz propio',
            'barcode': '8500000000017',
            'company_id': self.company_a.id,
        })
        report = self._launch()
        arroz = self._offer(report, 'fix-arroz')
        arroz.action_confirm_equivalence()
        self.product_price.invalidate_recordset()
        self.assertAlmostEqual(self.product_price.list_price, self.product_list_price)
        self.assertAlmostEqual(
            self.product_price.with_company(self.company_a).standard_price,
            self.product_standard_price,
        )

        site_b = self.env['competitor_watch.site'].create({
            'name': 'Fixture Eq Store B',
            'url': 'https://fixture-eq-b.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': self.company_b.id,
        })
        report_b = self._launch(site=site_b, user=self.user_b)
        Equivalence = self.env['competitor_watch.equivalence']
        eqs_a = Equivalence.with_user(self.user_a).with_company(self.company_a).search([
            ('offer_id.report_id', '=', report.id),
        ])
        self.assertTrue(eqs_a)
        with self.assertRaises(AccessError):
            Equivalence.with_user(self.user_b).with_company(self.company_b).browse(
                eqs_a.ids
            ).read(['state'])
        eqs_b_visible = Equivalence.with_user(self.user_b).with_company(self.company_b).search([
            ('offer_id.report_id', '=', report_b.id),
        ])
        # company B has no matching products → possibly empty; isolation is the point
        self.assertTrue(
            all(eq.company_id == self.company_b for eq in eqs_b_visible)
        )
