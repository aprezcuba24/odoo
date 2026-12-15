# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompetitorWatchScaffold(TransactionCase):
    def test_root_menu_and_groups_exist(self):
        menu = self.env.ref('competitor_watch.menu_competitor_watch_root')
        self.assertEqual(menu.name, 'Competencia')
        self.assertFalse(menu.parent_id)

        user_group = self.env.ref('competitor_watch.group_competitor_watch_user')
        manager_group = self.env.ref('competitor_watch.group_competitor_watch_manager')
        internal_user = self.env.ref('base.group_user')

        self.assertEqual(user_group.implied_ids, internal_user)
        self.assertIn(user_group, manager_group.implied_ids)
        salesman = self.env.ref(
            'sales_team.group_sale_salesman',
            raise_if_not_found=False,
        )
        if salesman:
            self.assertNotIn(salesman, user_group.implied_ids)
            self.assertNotIn(salesman, manager_group.implied_ids)
