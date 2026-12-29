# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMerchantStoreApiUser(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({
            'name': 'API User Co A',
            'order_bridge_slug': 'api-user-co-a',
        })
        cls.company_b = Company.create({
            'name': 'API User Co B',
            'order_bridge_slug': 'api-user-co-b',
        })
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('merchant_store.group_merchant_store_user')
        group_base = cls.env.ref('base.group_user')
        cls.staff_a = Users.create({
            'name': 'API Staff A',
            'login': 'api_staff_a',
            'password': 'api_staff_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.staff_b = Users.create({
            'name': 'API Staff B',
            'login': 'api_staff_b',
            'password': 'api_staff_b',
            'company_id': cls.company_b.id,
            'company_ids': [Command.set([cls.company_b.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.api_group = cls.env.ref('merchant_store.group_merchant_store_api')

    def _api_users(self, staff, company):
        return self.env['res.users'].with_user(staff).with_company(company).with_context(
            merchant_store_api_user=True,
            no_reset_password=True,
        )

    def test_api_group_exists_without_internal_implication(self):
        self.assertTrue(self.api_group)
        self.assertFalse(self.api_group.privilege_id)
        self.assertFalse(self.api_group.implied_ids)
        self.assertNotIn(self.env.ref('base.group_user'), self.api_group.all_implied_ids)
        self.assertNotIn(self.env.ref('base.group_portal'), self.api_group.all_implied_ids)
        self.assertNotIn(
            self.env.ref('merchant_store.group_merchant_store_user'),
            self.api_group.all_implied_ids,
        )

        menu = self.env.ref('merchant_store.menu_merchant_store_api_user')
        self.assertEqual(menu.parent_id, self.env.ref('merchant_store.menu_merchant_store_root'))
        self.assertEqual(menu.action, self.env.ref('merchant_store.action_merchant_store_api_user'))

    def test_staff_creates_api_user_without_internal_groups(self):
        api_user = self._api_users(self.staff_a, self.company_a).create({
            'name': 'Responsable A',
            'login': 'responsable_a',
            'new_password': 'responsable_a',
            'group_ids': [Command.set([self.env.ref('base.group_user').id])],
        })
        api_user.invalidate_recordset()
        self.assertEqual(api_user.company_id, self.company_a)
        self.assertTrue(api_user.merchant_store_is_api_user)
        self.assertTrue(api_user.share)
        self.assertIn(self.api_group, api_user.group_ids)
        self.assertNotIn(self.env.ref('base.group_user'), api_user.all_group_ids)
        self.assertNotIn(self.env.ref('base.group_portal'), api_user.all_group_ids)
        self.assertNotIn(self.env.ref('base.group_public'), api_user.all_group_ids)
        self.assertNotIn(
            self.env.ref('merchant_store.group_merchant_store_user'),
            api_user.all_group_ids,
        )
        self.assertFalse(api_user.has_group('base.group_user'))

    def test_staff_create_with_new_password_can_authenticate(self):
        password = 'responsable_form_password'
        api_user = self._api_users(self.staff_a, self.company_a).create({
            'name': 'Responsable Formulario',
            'login': 'responsable_formulario',
            'new_password': password,
        })
        authenticated = self.env['res.users'].merchant_store_authenticate_admin(
            api_user.login,
            password,
        )
        self.assertEqual(authenticated, api_user)

        api_user.with_user(self.staff_a).with_company(self.company_a).with_context(
            merchant_store_api_user=True,
            no_reset_password=True,
        ).write({'new_password': 'responsable_form_password_2'})
        self.assertFalse(self.env['res.users'].merchant_store_authenticate_admin(
            api_user.login,
            password,
        ))
        self.assertEqual(
            self.env['res.users'].merchant_store_authenticate_admin(
                api_user.login,
                'responsable_form_password_2',
            ),
            api_user,
        )

    def test_staff_of_other_company_cannot_see_api_user(self):
        api_user_a = self._api_users(self.staff_a, self.company_a).create({
            'name': 'Responsable Aislado A',
            'login': 'responsable_aislado_a',
            'new_password': 'responsable_aislado_a',
        })
        api_user_b = self._api_users(self.staff_b, self.company_b).create({
            'name': 'Responsable Aislado B',
            'login': 'responsable_aislado_b',
            'new_password': 'responsable_aislado_b',
        })

        found_a = self._api_users(self.staff_a, self.company_a).search([])
        found_b = self._api_users(self.staff_b, self.company_b).search([])
        self.assertIn(api_user_a, found_a)
        self.assertNotIn(api_user_b, found_a)
        self.assertIn(api_user_b, found_b)
        self.assertNotIn(api_user_a, found_b)

        with self.assertRaises(AccessError):
            api_user_b.with_user(self.staff_a).with_company(self.company_a).with_context(
                merchant_store_api_user=True,
            ).read(['name'])

    def test_internal_merchant_user_is_not_converted_to_api_account(self):
        with self.assertRaises(ValidationError):
            self.staff_a.write({
                'group_ids': [Command.link(self.api_group.id)],
            })

        with self.assertRaises(AccessError):
            self.staff_a.with_user(self.staff_a).with_company(self.company_a).with_context(
                merchant_store_api_user=True,
            ).write({'name': 'No API'})

        self.staff_a.invalidate_recordset()
        self.assertFalse(self.staff_a.merchant_store_is_api_user)
        self.assertTrue(self.staff_a.has_group('base.group_user'))
        self.assertTrue(self.staff_a.has_group('merchant_store.group_merchant_store_user'))
        self.assertNotIn(self.api_group, self.staff_a.all_group_ids)

    def test_staff_cannot_create_users_outside_api_screen(self):
        with self.assertRaises(AccessError):
            self.env['res.users'].with_user(self.staff_a).with_company(self.company_a).with_context(
                no_reset_password=True,
            ).create({
                'name': 'Sin pantalla API',
                'login': 'sin_pantalla_api',
                'password': 'sin_pantalla_api',
            })
