# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.company_onboarding.hooks import backfill_partner_company_ids
from odoo.addons.company_onboarding.wizards.company_onboarding_wizard import TENANT_GROUP_XMLIDS


@tagged('post_install', '-at_install')
class TestPartnerCompanyIsolation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company'].sudo()
        cls.company_a = Company.create({
            'name': 'Partner Isolation A',
            'order_bridge_slug': 'partner-iso-a',
        })
        cls.company_b = Company.create({
            'name': 'Partner Isolation B',
            'order_bridge_slug': 'partner-iso-b',
        })
        group_ids = []
        for xid in TENANT_GROUP_XMLIDS:
            group = cls.env.ref(xid, raise_if_not_found=False)
            if group:
                group_ids.append(group.id)
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.user_a = Users.sudo().create({
            'name': 'Partner Shop A Owner',
            'login': 'partner_iso_a_owner',
            'password': 'partner_iso_a_owner',
            'company_id': cls.company_a.id,
            'company_ids': [(6, 0, [cls.company_a.id])],
            'group_ids': [(6, 0, group_ids)],
        })
        cls.user_a_staff = Users.sudo().create({
            'name': 'Partner Shop A Staff',
            'login': 'partner_iso_a_staff',
            'password': 'partner_iso_a_staff',
            'company_id': cls.company_a.id,
            'company_ids': [(6, 0, [cls.company_a.id])],
            'group_ids': [(6, 0, group_ids)],
        })
        cls.user_b = Users.sudo().create({
            'name': 'Partner Shop B Owner',
            'login': 'partner_iso_b_owner',
            'password': 'partner_iso_b_owner',
            'company_id': cls.company_b.id,
            'company_ids': [(6, 0, [cls.company_b.id])],
            'group_ids': [(6, 0, group_ids)],
        })
        Partner = cls.env['res.partner'].sudo()
        cls.customer_a = Partner.create({
            'name': 'Cliente Isolation A',
            'company_id': cls.company_a.id,
            'customer_rank': 1,
        })
        cls.customer_b = Partner.create({
            'name': 'Cliente Isolation B',
            'company_id': cls.company_b.id,
            'customer_rank': 1,
        })
        cls.customer_shared = Partner.create({
            'name': 'Cliente Isolation Shared',
            'customer_rank': 1,
        })
        cls.env.cr.execute(
            'UPDATE res_partner SET company_id = NULL WHERE id = %s',
            [cls.customer_shared.id],
        )
        cls.customer_shared.invalidate_recordset(['company_id'])

    def _partners_as(self, user, company):
        return self.env['res.partner'].with_user(user).with_company(company)

    def _users_as(self, user, company):
        return self.env['res.users'].with_user(user).with_company(company)

    def test_tenant_cannot_see_other_company_customers(self):
        partners_a = self._partners_as(self.user_a, self.company_a)
        self.assertTrue(partners_a.search([('id', '=', self.customer_a.id)]))
        self.assertFalse(partners_a.search([('id', '=', self.customer_b.id)]))
        self.assertFalse(partners_a.search([('id', '=', self.customer_shared.id)]))

        partners_b = self._partners_as(self.user_b, self.company_b)
        self.assertTrue(partners_b.search([('id', '=', self.customer_b.id)]))
        self.assertFalse(partners_b.search([('id', '=', self.customer_a.id)]))
        self.assertFalse(partners_b.search([('id', '=', self.customer_shared.id)]))

    def test_tenant_cannot_see_other_company_users(self):
        users_a = self._users_as(self.user_a, self.company_a)
        self.assertTrue(users_a.search([('id', '=', self.user_a.id)]))
        self.assertTrue(users_a.search([('id', '=', self.user_a_staff.id)]))
        self.assertFalse(users_a.search([('id', '=', self.user_b.id)]))

        partners_a = self._partners_as(self.user_a, self.company_a)
        self.assertTrue(partners_a.search([('id', '=', self.user_a.partner_id.id)]))
        self.assertTrue(partners_a.search([('id', '=', self.user_a_staff.partner_id.id)]))
        self.assertFalse(partners_a.search([('id', '=', self.user_b.partner_id.id)]))

        users_b = self._users_as(self.user_b, self.company_b)
        self.assertTrue(users_b.search([('id', '=', self.user_b.id)]))
        self.assertFalse(users_b.search([('id', '=', self.user_a.id)]))
        self.assertFalse(
            self._partners_as(self.user_b, self.company_b).search([
                ('id', '=', self.user_a.partner_id.id),
            ]),
        )

    def test_tenant_create_stamps_partner_company(self):
        partner = self._partners_as(self.user_a, self.company_a).create({
            'name': 'Cliente creado por A',
        })
        self.assertEqual(partner.company_id, self.company_a)

    def test_clearing_partner_company_restamps_current_company(self):
        partner = self._partners_as(self.user_a, self.company_a).create({
            'name': 'Cliente sin compañía al guardar',
        })
        partner.write({'company_id': False})
        partner.invalidate_recordset(['company_id'])
        self.assertEqual(partner.company_id, self.company_a)

    def test_tenant_user_stamps_partner_company(self):
        self.assertEqual(self.user_a.partner_id.company_id, self.company_a)
        self.assertEqual(self.user_b.partner_id.company_id, self.company_b)

    def test_register_same_phone_creates_partner_per_company(self):
        Device = self.env['order_bridge.device'].sudo()
        first = Device.register_or_get('60022211', 'partner-iso-key-a', company=self.company_a)
        second = Device.register_or_get('60022211', 'partner-iso-key-b', company=self.company_b)
        self.assertEqual(first['partner'].company_id, self.company_a)
        self.assertEqual(second['partner'].company_id, self.company_b)
        self.assertNotEqual(first['partner'], second['partner'])
        self.assertFalse(
            self._partners_as(self.user_a, self.company_a).search([
                ('id', '=', second['partner'].id),
            ]),
        )

    def test_register_does_not_reuse_shared_partner(self):
        shared = self.env['res.partner'].sudo().create({
            'name': '60033311',
            'phone': '60033311',
        })
        self.env.cr.execute(
            'UPDATE res_partner SET company_id = NULL WHERE id = %s',
            [shared.id],
        )
        shared.invalidate_recordset(['company_id'])
        result = self.env['order_bridge.device'].sudo().register_or_get(
            '60033311', 'partner-iso-shared-key', company=self.company_a,
        )
        self.assertNotEqual(result['partner'], shared)
        self.assertEqual(result['partner'].company_id, self.company_a)

    def test_api_search_customers_is_company_scoped(self):
        if not hasattr(self.env['res.partner'], 'api_search_customers'):
            self.skipTest('mcp_api not installed')
        Device = self.env['order_bridge.device'].sudo()
        Device.create({
            'device_key': 'partner-iso-mcp-a',
            'partner_id': self.customer_a.id,
            'company_id': self.company_a.id,
            'phone': '60044411',
            'active': True,
        })
        Device.create({
            'device_key': 'partner-iso-mcp-b',
            'partner_id': self.customer_b.id,
            'company_id': self.company_b.id,
            'phone': '60044412',
            'active': True,
        })
        self.customer_a.invalidate_recordset(['order_bridge_registered'])
        self.customer_b.invalidate_recordset(['order_bridge_registered'])
        ids_a = {
            row['id']
            for row in self._partners_as(self.user_a, self.company_a).api_search_customers(
                limit=20,
            )
        }
        ids_b = {
            row['id']
            for row in self._partners_as(self.user_b, self.company_b).api_search_customers(
                limit=20,
            )
        }
        self.assertIn(self.customer_a.id, ids_a)
        self.assertNotIn(self.customer_b.id, ids_a)
        self.assertIn(self.customer_b.id, ids_b)
        self.assertNotIn(self.customer_a.id, ids_b)

    def test_pos_loads_only_company_partners(self):
        config = self.env['pos.config'].sudo().search([
            ('company_id', '=', self.company_a.id),
        ], limit=1)
        if not config:
            self.skipTest('no pos.config for company A')
        loaded_ids = {row[0] for row in config.get_limited_partners_loading()}
        self.assertIn(self.customer_a.id, loaded_ids)
        self.assertNotIn(self.customer_b.id, loaded_ids)
        self.assertNotIn(self.customer_shared.id, loaded_ids)

    def test_backfill_assigns_device_company_to_partner(self):
        partner = self.env['res.partner'].sudo().create({
            'name': 'Cliente backfill device',
            'phone': '60055511',
            'company_id': self.company_a.id,
        })
        self.env['order_bridge.device'].sudo().create({
            'device_key': 'partner-iso-backfill',
            'partner_id': partner.id,
            'company_id': self.company_a.id,
            'phone': '60055511',
            'active': True,
        })
        self.env.cr.execute(
            'UPDATE res_partner SET company_id = NULL WHERE id = %s',
            [partner.id],
        )
        partner.invalidate_recordset(['company_id'])
        self.assertFalse(partner.company_id)
        backfill_partner_company_ids(self.env)
        partner.invalidate_recordset(['company_id'])
        self.assertEqual(partner.company_id, self.company_a)

    def test_partner_address_hidden_across_companies(self):
        municipality = self.env['order_bridge.municipality'].sudo().create({
            'name': 'Municipio Isolation B',
            'company_id': self.company_b.id,
        })
        neighborhood = self.env['order_bridge.neighborhood'].sudo().create({
            'name': 'Barrio Isolation B',
            'municipality_id': municipality.id,
            'company_id': self.company_b.id,
        })
        addr_b = self.env['order_bridge.partner_address'].sudo().create({
            'partner_id': self.customer_b.id,
            'street': 'Calle B',
            'municipality_id': municipality.id,
            'neighborhood_id': neighborhood.id,
        })
        visible = self.env['order_bridge.partner_address'].with_user(
            self.user_a,
        ).with_company(self.company_a).search([('id', '=', addr_b.id)])
        self.assertFalse(visible)

    def _platform_partner_ids(self):
        return [
            self.env.ref('base.partner_root').id,
            self.env.ref('base.public_partner').id,
            self.env.ref('base.partner_admin').id,
            self.env.ref('base.template_portal_user_id').partner_id.id,
        ]

    def _subscribe_platform_followers(self, record):
        record.sudo().message_subscribe(partner_ids=self._platform_partner_ids())

    def test_tenant_can_read_platform_partners(self):
        partners_a = self._partners_as(self.user_a, self.company_a).with_context(
            active_test=False,
        )
        for partner_id in self._platform_partner_ids():
            partner = partners_a.browse(partner_id)
            partner.check_access('read')
            self.assertTrue(partner.name)

        users_a = self._users_as(self.user_a, self.company_a).with_context(
            active_test=False,
        )
        for xmlid in (
            'base.user_root',
            'base.public_user',
            'base.user_admin',
            'base.template_portal_user_id',
        ):
            user = users_a.browse(self.env.ref(xmlid).id)
            user.check_access('read')
            self.assertTrue(user.login)

    def test_tenant_can_open_order_product_customer_with_platform_followers(self):
        order = self.env['sale.order'].sudo().with_company(self.company_a).create({
            'partner_id': self.customer_a.id,
            'company_id': self.company_a.id,
        })
        product = self.env['product.template'].sudo().with_company(self.company_a).create({
            'name': 'Producto detalle isolation A',
            'company_id': self.company_a.id,
        })
        self._subscribe_platform_followers(order)
        self._subscribe_platform_followers(product)
        self._subscribe_platform_followers(self.customer_a)
        # Inactive platform partners are not auto-subscribed; attach them as followers.
        Followers = self.env['mail.followers'].sudo()
        for record in (order, product, self.customer_a):
            for partner_id in self._platform_partner_ids():
                if not Followers.search_count([
                    ('res_model', '=', record._name),
                    ('res_id', '=', record.id),
                    ('partner_id', '=', partner_id),
                ]):
                    Followers.create({
                        'res_model': record._name,
                        'res_id': record.id,
                        'partner_id': partner_id,
                    })

        order_a = order.with_user(self.user_a).with_company(self.company_a)
        product_a = product.with_user(self.user_a).with_company(self.company_a)
        customer_a = self._partners_as(self.user_a, self.company_a).browse(
            self.customer_a.id,
        )

        order_a.read(['name', 'partner_id', 'user_id', 'create_uid', 'message_follower_ids'])
        product_a.read(['name', 'message_follower_ids'])
        customer_a.read(['name', 'message_follower_ids'])

        self.assertTrue(order_a.message_follower_ids.mapped('name'))
        self.assertTrue(product_a.message_follower_ids.mapped('name'))
        self.assertTrue(customer_a.message_follower_ids.mapped('name'))

        order_a.web_read({
            'name': {},
            'partner_id': {'fields': {'display_name': {}}},
            'message_follower_ids': {'fields': {'name': {}, 'partner_id': {}}},
        })
        product_a.web_read({
            'name': {},
            'message_follower_ids': {'fields': {'name': {}, 'partner_id': {}}},
        })
        customer_a.web_read({
            'name': {},
            'message_follower_ids': {'fields': {'name': {}, 'partner_id': {}}},
        })
