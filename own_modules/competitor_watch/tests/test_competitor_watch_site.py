# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompetitorWatchSite(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({'name': 'Competitor Co A'})
        cls.company_b = Company.create({'name': 'Competitor Co B'})
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('competitor_watch.group_competitor_watch_user')
        group_base = cls.env.ref('base.group_user')
        cls.user_a = Users.create({
            'name': 'Competitor User A',
            'login': 'competitor_user_a',
            'password': 'competitor_user_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_b = Users.create({
            'name': 'Competitor User B',
            'login': 'competitor_user_b',
            'password': 'competitor_user_b',
            'company_id': cls.company_b.id,
            'company_ids': [Command.set([cls.company_b.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.user_no_group = Users.create({
            'name': 'Competitor No Group',
            'login': 'competitor_no_group',
            'password': 'competitor_no_group',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id])],
        })

    def test_create_site_defaults_and_fields(self):
        Site = self.env['competitor_watch.site'].with_company(self.company_a)
        site = Site.create({
            'name': 'Tienda Demo',
            'url': 'https://ejemplo.com/catalogo',
            'adapter_code': 'fixture',
            'metadata': {'store_id': 'abc', 'city': 'Habana'},
        })
        self.assertEqual(site.name, 'Tienda Demo')
        self.assertEqual(site.url, 'https://ejemplo.com/catalogo')
        self.assertEqual(site.adapter_code, 'fixture')
        self.assertTrue(site.active)
        self.assertEqual(site.company_id, self.company_a)
        self.assertEqual(site.metadata, {'store_id': 'abc', 'city': 'Habana'})
        self.assertIn('store_id', site.metadata_text)

    def test_empty_metadata_allowed(self):
        site = self.env['competitor_watch.site'].with_company(self.company_a).create({
            'name': 'Sin metadatos',
            'url': 'http://ejemplo.com',
            'adapter_code': 'fixture',
        })
        self.assertFalse(site.metadata)
        self.assertFalse(site.metadata_text)

    def test_url_must_be_http_or_https(self):
        Site = self.env['competitor_watch.site'].with_company(self.company_a)
        with self.assertRaises(ValidationError):
            Site.create({
                'name': 'URL mala',
                'url': 'ftp://ejemplo.com',
                'adapter_code': 'fixture',
            })
        with self.assertRaises(ValidationError):
            Site.create({
                'name': 'URL relativa',
                'url': 'ejemplo.com',
                'adapter_code': 'fixture',
            })

    def test_metadata_must_be_object(self):
        Site = self.env['competitor_watch.site'].with_company(self.company_a)
        with self.assertRaises(ValidationError):
            Site.create({
                'name': 'Lista',
                'url': 'https://ejemplo.com',
                'adapter_code': 'fixture',
                'metadata': ['a', 'b'],
            })
        with self.assertRaises(ValidationError):
            Site.create({
                'name': 'Escalar',
                'url': 'https://ejemplo.com',
                'adapter_code': 'fixture',
                'metadata': 'texto',
            })

    def test_metadata_text_roundtrip_and_invalid_json(self):
        site = self.env['competitor_watch.site'].with_company(self.company_a).create({
            'name': 'Texto metadatos',
            'url': 'https://ejemplo.com',
            'adapter_code': 'fixture',
        })
        site.metadata_text = '{"city": "Santiago"}'
        self.assertEqual(site.metadata, {'city': 'Santiago'})

        with self.assertRaises(ValidationError):
            site.metadata_text = '["no", "objeto"]'
        with self.assertRaises(ValidationError):
            site.metadata_text = '{invalid'

        site.metadata_text = ''
        self.assertFalse(site.metadata)

    def test_adapter_code_trimmed_and_not_blank(self):
        site = self.env['competitor_watch.site'].with_company(self.company_a).create({
            'name': 'Codigo',
            'url': 'https://ejemplo.com',
            'adapter_code': '  fixture  ',
        })
        self.assertEqual(site.adapter_code, 'fixture')
        with self.assertRaises(ValidationError):
            site.write({'adapter_code': '   '})

    def test_adapter_selection_and_setup_help(self):
        Site = self.env['competitor_watch.site']
        selection = dict(Site._selection_adapter_code())
        self.assertIn('fixture', selection)
        self.assertIn('elyerro', selection)
        self.assertEqual(selection['fixture'], 'Fixture (prueba)')
        self.assertEqual(selection['elyerro'], 'El Yerro')

        site = Site.with_company(self.company_a).create({
            'name': 'Con ayuda',
            'url': 'https://elyerromenu.com/b/l-and-g-bodegon',
            'adapter_code': 'elyerro',
        })
        self.assertIn('business_slug', site.adapter_setup_help)
        self.assertIn('l-and-g-bodegon', site.adapter_setup_help)

        site.adapter_code = 'fixture'
        self.assertIn('Metadatos', site.adapter_setup_help)
        self.assertNotIn('business_slug', site.adapter_setup_help)

    def test_company_isolation_search_and_browse(self):
        Site = self.env['competitor_watch.site']
        site_a = Site.create({
            'name': 'Site A',
            'url': 'https://a.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': self.company_a.id,
        })
        site_b = Site.create({
            'name': 'Site B',
            'url': 'https://b.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': self.company_b.id,
        })

        found_a = Site.with_user(self.user_a).with_company(self.company_a).search([])
        found_b = Site.with_user(self.user_b).with_company(self.company_b).search([])
        self.assertEqual(found_a, site_a)
        self.assertEqual(found_b, site_b)

        with self.assertRaises(AccessError):
            site_b.with_user(self.user_a).with_company(self.company_a).read(['name'])

    def test_user_without_group_cannot_read(self):
        site = self.env['competitor_watch.site'].create({
            'name': 'Hidden Site',
            'url': 'https://ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': self.company_a.id,
        })
        with self.assertRaises(AccessError):
            site.with_user(self.user_no_group).read(['name'])

    def test_menu_and_action_exist(self):
        menu = self.env.ref('competitor_watch.menu_competitor_watch_site')
        action = self.env.ref('competitor_watch.action_competitor_watch_site')
        self.assertEqual(menu.name, 'Sitios')
        self.assertEqual(menu.parent_id, self.env.ref('competitor_watch.menu_competitor_watch_root'))
        self.assertEqual(menu.action, action)
        self.assertEqual(action.res_model, 'competitor_watch.site')
