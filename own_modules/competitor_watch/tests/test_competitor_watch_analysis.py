# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompetitorWatchAnalysis(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({'name': 'Competitor Analysis Co A'})
        cls.company_b = Company.create({'name': 'Competitor Analysis Co B'})
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('competitor_watch.group_competitor_watch_user')
        group_base = cls.env.ref('base.group_user')
        cls.user_a = Users.create({
            'name': 'Competitor Analysis User A',
            'login': 'competitor_analysis_user_a',
            'password': 'competitor_analysis_user_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_b = Users.create({
            'name': 'Competitor Analysis User B',
            'login': 'competitor_analysis_user_b',
            'password': 'competitor_analysis_user_b',
            'company_id': cls.company_b.id,
            'company_ids': [Command.set([cls.company_b.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.site_a = cls.env['competitor_watch.site'].create({
            'name': 'Fixture Analysis Store A',
            'url': 'https://fixture-analysis-a.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': cls.company_a.id,
        })
        cls.site_b = cls.env['competitor_watch.site'].create({
            'name': 'Fixture Analysis Store B',
            'url': 'https://fixture-analysis-b.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': cls.company_b.id,
        })

    def _launch(self, site, user):
        site = site.with_user(user).with_company(user.company_id)
        action = site.action_launch()
        return self.env['competitor_watch.report'].browse(action['res_id'])

    def test_analysis_menu_and_action(self):
        menu = self.env.ref('competitor_watch.menu_competitor_watch_analysis')
        action = self.env.ref('competitor_watch.action_competitor_watch_report')
        self.assertEqual(menu.name, 'Análisis')
        self.assertEqual(
            menu.parent_id,
            self.env.ref('competitor_watch.menu_competitor_watch_root'),
        )
        self.assertEqual(menu.action, action)
        self.assertEqual(action.res_model, 'competitor_watch.report')
        self.assertFalse(action.domain)
        self.assertIn("'create': False", action.context or '')

    def test_report_search_groups_by_site(self):
        action = self.env.ref('competitor_watch.action_competitor_watch_report')
        search_view = self.env.ref('competitor_watch.view_competitor_watch_report_search')
        self.assertEqual(action.search_view_id, search_view)
        arch = search_view.arch_db or ''
        self.assertIn('name="group_by_site"', arch)
        self.assertIn('group_by', arch)
        self.assertIn('site_id', arch)
        self.assertIn('name="done"', arch)
        self.assertIn('name="failed"', arch)

    def test_analysis_list_company_isolation(self):
        report_a = self._launch(self.site_a, self.user_a)
        report_b = self._launch(self.site_b, self.user_b)
        Report = self.env['competitor_watch.report']
        found_a = Report.with_user(self.user_a).with_company(self.company_a).search([])
        found_b = Report.with_user(self.user_b).with_company(self.company_b).search([])
        self.assertIn(report_a, found_a)
        self.assertNotIn(report_b, found_a)
        self.assertIn(report_b, found_b)
        self.assertNotIn(report_a, found_b)
        with self.assertRaises(AccessError):
            report_b.with_user(self.user_a).with_company(self.company_a).read(['name'])
