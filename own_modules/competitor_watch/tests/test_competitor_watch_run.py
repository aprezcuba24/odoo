# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.competitor_watch.adapters.base import BaseAdapter
from odoo.addons.competitor_watch.adapters.registry import ADAPTERS, register_adapter


@tagged('post_install', '-at_install')
class TestCompetitorWatchRun(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({'name': 'Competitor Run Co A'})
        cls.company_b = Company.create({'name': 'Competitor Run Co B'})
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('competitor_watch.group_competitor_watch_user')
        group_base = cls.env.ref('base.group_user')
        cls.user_a = Users.create({
            'name': 'Competitor Run User A',
            'login': 'competitor_run_user_a',
            'password': 'competitor_run_user_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_b = Users.create({
            'name': 'Competitor Run User B',
            'login': 'competitor_run_user_b',
            'password': 'competitor_run_user_b',
            'company_id': cls.company_b.id,
            'company_ids': [Command.set([cls.company_b.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_no_group = Users.create({
            'name': 'Competitor Run No Group',
            'login': 'competitor_run_no_group',
            'password': 'competitor_run_no_group',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id])],
        })
        cls.site_a = cls.env['competitor_watch.site'].create({
            'name': 'Fixture Store A',
            'url': 'https://fixture-a.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': cls.company_a.id,
        })
        cls.product = cls.env['product.product'].with_company(cls.company_a).create({
            'name': 'Producto propio prueba',
            'list_price': 10.0,
            'standard_price': 4.0,
            'company_id': cls.company_a.id,
        })
        cls.product_list_price = cls.product.list_price
        cls.product_standard_price = cls.product.with_company(cls.company_a).standard_price

    def _launch(self, site, user=None):
        site = site.with_user(user) if user else site
        if user:
            site = site.with_company(user.company_id)
        return site.action_launch()

    def test_fixture_run_creates_done_report_with_offers(self):
        action = self._launch(self.site_a, self.user_a)
        report = self.env['competitor_watch.report'].browse(action['res_id'])
        self.assertEqual(report.state, 'done')
        self.assertFalse(report.error_message)
        self.assertEqual(report.site_id, self.site_a)
        self.assertEqual(report.company_id, self.company_a)
        self.assertEqual(report.user_id, self.user_a)
        self.assertEqual(len(report.offer_ids), 2)

        by_ext = {o.external_id: o for o in report.offer_ids}
        arroz = by_ext['fix-arroz']
        self.assertEqual(arroz.name, 'Arroz 1 kg')
        self.assertAlmostEqual(arroz.price, 1.50)
        self.assertEqual(arroz.currency, 'CUP')
        self.assertEqual(arroz.barcode, '8500000000017')
        self.assertTrue(arroz.url)

        aceite = by_ext['fix-aceite']
        self.assertEqual(aceite.name, 'Aceite 1 L')
        self.assertAlmostEqual(aceite.price, 3.25)
        self.assertEqual(aceite.currency, 'CUP')
        self.assertFalse(aceite.barcode)

    def test_second_run_does_not_change_first_report(self):
        action1 = self._launch(self.site_a, self.user_a)
        report1 = self.env['competitor_watch.report'].browse(action1['res_id'])
        offer_ids_1 = report1.offer_ids.ids
        snapshot = [
            (o.external_id, o.name, o.price, o.currency)
            for o in report1.offer_ids.sorted('external_id')
        ]

        action2 = self._launch(self.site_a, self.user_a)
        report2 = self.env['competitor_watch.report'].browse(action2['res_id'])
        self.assertNotEqual(report1, report2)
        self.assertEqual(report1.state, 'done')
        self.assertEqual(report1.offer_ids.ids, offer_ids_1)
        self.assertEqual(
            [
                (o.external_id, o.name, o.price, o.currency)
                for o in report1.offer_ids.sorted('external_id')
            ],
            snapshot,
        )
        self.assertEqual(report2.state, 'done')
        self.assertEqual(len(report2.offer_ids), 2)
        self.assertEqual(self.site_a.report_count, 2)

    def test_extra_metadata_does_not_block_fixture(self):
        self.site_a.metadata = {'city': 'Habana', 'store_id': 'x'}
        action = self._launch(self.site_a, self.user_a)
        report = self.env['competitor_watch.report'].browse(action['res_id'])
        self.assertEqual(report.state, 'done')
        self.assertEqual(len(report.offer_ids), 2)

    def test_unknown_adapter_marks_report_failed(self):
        site = self.env['competitor_watch.site'].create({
            'name': 'Unknown Adapter',
            'url': 'https://unknown.ejemplo.com',
            'adapter_code': 'no_existe',
            'company_id': self.company_a.id,
        })
        action = self._launch(site, self.user_a)
        report = self.env['competitor_watch.report'].browse(action['res_id'])
        self.assertEqual(report.state, 'failed')
        self.assertTrue(report.error_message)
        self.assertIn('no_existe', report.error_message)
        self.assertFalse(report.offer_ids)

    def test_inactive_site_raises_without_report(self):
        self.site_a.active = False
        before = self.env['competitor_watch.report'].search_count([
            ('site_id', '=', self.site_a.id),
        ])
        with self.assertRaises(UserError):
            self._launch(self.site_a, self.user_a)
        after = self.env['competitor_watch.report'].search_count([
            ('site_id', '=', self.site_a.id),
        ])
        self.assertEqual(before, after)

    def test_missing_required_metadata_fails_report(self):
        @register_adapter
        class RequiresCityAdapter(BaseAdapter):
            code = 'test_requires_city'
            required_metadata_keys = ('city',)

            def fetch_offers(self, site):
                return []

        try:
            site = self.env['competitor_watch.site'].create({
                'name': 'Needs City',
                'url': 'https://needs-city.ejemplo.com',
                'adapter_code': 'test_requires_city',
                'company_id': self.company_a.id,
                'metadata': {'other': 'x'},
            })
            action = self._launch(site, self.user_a)
            report = self.env['competitor_watch.report'].browse(action['res_id'])
            self.assertEqual(report.state, 'failed')
            self.assertIn('city', report.error_message)
            self.assertFalse(report.offer_ids)
        finally:
            ADAPTERS.pop('test_requires_city', None)

    def test_blank_required_metadata_fails_report(self):
        @register_adapter
        class RequiresStoreAdapter(BaseAdapter):
            code = 'test_requires_store'
            required_metadata_keys = ('store_id',)

            def fetch_offers(self, site):
                return []

        try:
            site = self.env['competitor_watch.site'].create({
                'name': 'Blank Store',
                'url': 'https://blank-store.ejemplo.com',
                'adapter_code': 'test_requires_store',
                'company_id': self.company_a.id,
                'metadata': {'store_id': '   '},
            })
            action = self._launch(site, self.user_a)
            report = self.env['competitor_watch.report'].browse(action['res_id'])
            self.assertEqual(report.state, 'failed')
            self.assertIn('store_id', report.error_message)
            self.assertFalse(report.offer_ids)
        finally:
            ADAPTERS.pop('test_requires_store', None)

    def test_adapter_exception_fails_report(self):
        @register_adapter
        class RaisingAdapter(BaseAdapter):
            code = 'test_raises'
            required_metadata_keys = ()

            def fetch_offers(self, site):
                raise RuntimeError('boom de red simulada')

        try:
            site = self.env['competitor_watch.site'].create({
                'name': 'Raising',
                'url': 'https://raising.ejemplo.com',
                'adapter_code': 'test_raises',
                'company_id': self.company_a.id,
            })
            action = self._launch(site, self.user_a)
            report = self.env['competitor_watch.report'].browse(action['res_id'])
            self.assertEqual(report.state, 'failed')
            self.assertIn('boom de red simulada', report.error_message)
            self.assertFalse(report.offer_ids)
        finally:
            ADAPTERS.pop('test_raises', None)

    def test_invalid_payload_fails_and_keeps_previous(self):
        @register_adapter
        class InvalidPayloadAdapter(BaseAdapter):
            code = 'test_invalid_payload'
            required_metadata_keys = ()

            def fetch_offers(self, site):
                return [
                    {
                        'name': 'Ok',
                        'price': 1.0,
                        'currency': 'CUP',
                        'external_id': 'ok-1',
                    },
                    {
                        'name': 'Bad',
                        'price': -2.0,
                        'currency': 'CUP',
                        'external_id': 'bad-1',
                    },
                ]

        try:
            site = self.env['competitor_watch.site'].create({
                'name': 'Invalid Payload',
                'url': 'https://invalid.ejemplo.com',
                'adapter_code': 'fixture',
                'company_id': self.company_a.id,
            })
            action_ok = self._launch(site, self.user_a)
            report_ok = self.env['competitor_watch.report'].browse(action_ok['res_id'])
            self.assertEqual(report_ok.state, 'done')
            offer_ids = report_ok.offer_ids.ids

            site.adapter_code = 'test_invalid_payload'
            action_bad = self._launch(site, self.user_a)
            report_bad = self.env['competitor_watch.report'].browse(action_bad['res_id'])
            self.assertEqual(report_bad.state, 'failed')
            self.assertFalse(report_bad.offer_ids)
            self.assertTrue(report_bad.error_message)
            self.assertEqual(report_ok.state, 'done')
            self.assertEqual(report_ok.offer_ids.ids, offer_ids)
        finally:
            ADAPTERS.pop('test_invalid_payload', None)

    def test_duplicate_external_id_fails_report(self):
        @register_adapter
        class DupAdapter(BaseAdapter):
            code = 'test_dup_external'
            required_metadata_keys = ()

            def fetch_offers(self, site):
                return [
                    {
                        'name': 'Uno',
                        'price': 1.0,
                        'currency': 'CUP',
                        'external_id': 'same',
                    },
                    {
                        'name': 'Dos',
                        'price': 2.0,
                        'currency': 'CUP',
                        'external_id': 'same',
                    },
                ]

        try:
            site = self.env['competitor_watch.site'].create({
                'name': 'Dup Ext',
                'url': 'https://dup.ejemplo.com',
                'adapter_code': 'test_dup_external',
                'company_id': self.company_a.id,
            })
            action = self._launch(site, self.user_a)
            report = self.env['competitor_watch.report'].browse(action['res_id'])
            self.assertEqual(report.state, 'failed')
            self.assertIn('same', report.error_message)
            self.assertFalse(report.offer_ids)
        finally:
            ADAPTERS.pop('test_dup_external', None)

    def test_empty_offer_list_is_done(self):
        @register_adapter
        class EmptyAdapter(BaseAdapter):
            code = 'test_empty_list'
            required_metadata_keys = ()

            def fetch_offers(self, site):
                return []

        try:
            site = self.env['competitor_watch.site'].create({
                'name': 'Empty',
                'url': 'https://empty.ejemplo.com',
                'adapter_code': 'test_empty_list',
                'company_id': self.company_a.id,
            })
            action = self._launch(site, self.user_a)
            report = self.env['competitor_watch.report'].browse(action['res_id'])
            self.assertEqual(report.state, 'done')
            self.assertFalse(report.offer_ids)
            self.assertFalse(report.error_message)
        finally:
            ADAPTERS.pop('test_empty_list', None)

    def test_company_isolation_on_reports(self):
        site_b = self.env['competitor_watch.site'].create({
            'name': 'Fixture Store B',
            'url': 'https://fixture-b.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': self.company_b.id,
        })
        action_a = self._launch(self.site_a, self.user_a)
        action_b = self._launch(site_b, self.user_b)
        report_a = self.env['competitor_watch.report'].browse(action_a['res_id'])
        report_b = self.env['competitor_watch.report'].browse(action_b['res_id'])

        Report = self.env['competitor_watch.report']
        found_a = Report.with_user(self.user_a).with_company(self.company_a).search([])
        found_b = Report.with_user(self.user_b).with_company(self.company_b).search([])
        self.assertIn(report_a, found_a)
        self.assertNotIn(report_b, found_a)
        self.assertIn(report_b, found_b)
        self.assertNotIn(report_a, found_b)

        with self.assertRaises(AccessError):
            report_b.with_user(self.user_a).with_company(self.company_a).read(['name'])

        offer_b = report_b.offer_ids[:1]
        with self.assertRaises(AccessError):
            offer_b.with_user(self.user_a).with_company(self.company_a).read(['name'])

    def test_user_without_group_cannot_read_report(self):
        action = self._launch(self.site_a, self.user_a)
        report = self.env['competitor_watch.report'].browse(action['res_id'])
        with self.assertRaises(AccessError):
            report.with_user(self.user_no_group).read(['name'])
        offer = report.offer_ids[:1]
        with self.assertRaises(AccessError):
            offer.with_user(self.user_no_group).read(['name'])

    def test_no_cron_in_module(self):
        crons = self.env['ir.cron'].sudo().search([
            ('model_id.model', 'like', 'competitor_watch%'),
        ])
        self.assertFalse(crons)

    def test_product_prices_unchanged_after_run(self):
        self._launch(self.site_a, self.user_a)
        product = self.product.with_company(self.company_a)
        self.assertAlmostEqual(product.list_price, self.product_list_price)
        self.assertAlmostEqual(product.standard_price, self.product_standard_price)

    def test_open_reports_action(self):
        self._launch(self.site_a, self.user_a)
        action = self.site_a.action_open_reports()
        self.assertEqual(action['res_model'], 'competitor_watch.report')
        self.assertEqual(action['domain'], [('site_id', '=', self.site_a.id)])
        self.assertFalse(action['context'].get('create', True))
