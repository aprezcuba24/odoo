# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
from types import SimpleNamespace

from lxml import etree

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import HttpCase, TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.order_bridge.utils.municipality_company_migrate import (
    catalog_company_id,
    migrate_municipalities_to_companies,
    repair_municipality_companies,
    snapshot_origin_catalog,
)


@tagged('post_install', '-at_install')
class TestMunicipalityCompany(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({
            'name': 'Mun Co A',
            'order_bridge_slug': 'mun-co-a',
        })
        cls.company_b = Company.create({
            'name': 'Mun Co B',
            'order_bridge_slug': 'mun-co-b',
        })
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        manager_groups = [
            cls.env.ref('base.group_user').id,
            cls.env.ref('sales_team.group_sale_salesman').id,
            cls.env.ref('order_bridge.group_order_bridge_manager').id,
        ]
        user_groups = [
            cls.env.ref('base.group_user').id,
            cls.env.ref('sales_team.group_sale_salesman').id,
            cls.env.ref('order_bridge.group_order_bridge_user').id,
        ]
        cls.manager_a = Users.create({
            'name': 'Mun Manager A',
            'login': 'mun_manager_a',
            'password': 'mun_manager_a',
            'company_id': cls.company_a.id,
            'company_ids': [(6, 0, [cls.company_a.id])],
            'group_ids': [(6, 0, manager_groups)],
        })
        cls.user_a = Users.create({
            'name': 'Mun User A',
            'login': 'mun_user_a',
            'password': 'mun_user_a',
            'company_id': cls.company_a.id,
            'company_ids': [(6, 0, [cls.company_a.id])],
            'group_ids': [(6, 0, user_groups)],
        })
        cls.manager_b = Users.create({
            'name': 'Mun Manager B',
            'login': 'mun_manager_b',
            'password': 'mun_manager_b',
            'company_id': cls.company_b.id,
            'company_ids': [(6, 0, [cls.company_b.id])],
            'group_ids': [(6, 0, manager_groups)],
        })

    def test_manager_creates_and_other_company_cannot_see(self):
        mun = self.env['order_bridge.municipality'].with_user(self.manager_a).with_company(
            self.company_a
        ).create({'name': 'Plaza A'})
        self.assertEqual(mun.company_id, self.company_a)
        seen_a = self.env['order_bridge.municipality'].with_user(self.manager_a).with_company(
            self.company_a
        ).search([('name', '=', 'Plaza A')])
        seen_b = self.env['order_bridge.municipality'].with_user(self.manager_b).with_company(
            self.company_b
        ).search([('name', '=', 'Plaza A')])
        self.assertEqual(seen_a, mun)
        self.assertFalse(seen_b)

    def test_user_cannot_create_municipality(self):
        with self.assertRaises(AccessError):
            self.env['order_bridge.municipality'].with_user(self.user_a).with_company(
                self.company_a
            ).create({'name': 'No permitido'})

    def _partner_address_view_domains(self):
        arch = self.env['res.partner'].get_view(view_type='form')['arch']
        root = etree.fromstring(arch)
        municipalities = root.xpath(
            "//field[@name='order_bridge_partner_address_ids']"
            "//field[@name='municipality_id']",
        )
        neighborhoods = root.xpath(
            "//field[@name='order_bridge_partner_address_ids']"
            "//field[@name='neighborhood_id']",
        )
        self.assertTrue(
            municipalities, 'Falta municipality_id en la dirección Tienda Apk',
        )
        self.assertTrue(
            neighborhoods, 'Falta neighborhood_id en la dirección Tienda Apk',
        )
        return municipalities[0].get('domain'), neighborhoods[0].get('domain')

    def _eval_address_domain(self, domain, parent_company_id, municipality_id=False):
        return safe_eval(domain, {
            'parent': SimpleNamespace(company_id=parent_company_id or False),
            'municipality_id': municipality_id or False,
            'current_company_id': self.company_a.id,
            'uid': self.env.uid,
            'context': dict(self.env.context),
            'allowed_company_ids': self.env.companies.ids,
        })

    def _clear_partner_company(self, partner):
        self.env.cr.execute(
            'UPDATE res_partner SET company_id = NULL WHERE id = %s',
            (partner.id,),
        )
        partner.invalidate_recordset(['company_id'])

    def test_partner_form_municipality_domain_for_new_and_saved_partner(self):
        mun_domain, nbh_domain = self._partner_address_view_domains()
        mun_a = self.env['order_bridge.municipality'].create({
            'name': 'Mun Form A',
            'company_id': self.company_a.id,
        })
        nbh_a = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Form A',
            'municipality_id': mun_a.id,
        })
        mun_b = self.env['order_bridge.municipality'].create({
            'name': 'Mun Form B',
            'company_id': self.company_b.id,
        })
        self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Form B',
            'municipality_id': mun_b.id,
        })

        new_domain = self._eval_address_domain(mun_domain, False)
        found_new = self.env['order_bridge.municipality'].search(new_domain)
        self.assertIn(mun_a, found_new)
        self.assertNotIn(mun_b, found_new)
        nbh_found = self.env['order_bridge.neighborhood'].search(
            self._eval_address_domain(nbh_domain, False, mun_a.id),
        )
        self.assertIn(nbh_a, nbh_found)

        saved = self.env['res.partner'].create({
            'name': 'Cliente Sin Compania',
            'company_id': self.company_a.id,
        })
        self._clear_partner_company(saved)
        self.assertFalse(saved.company_id)
        found_saved = self.env['order_bridge.municipality'].search(
            self._eval_address_domain(mun_domain, saved.company_id.id),
        )
        self.assertIn(mun_a, found_saved)
        self.assertNotIn(mun_b, found_saved)
        self.env['order_bridge.partner_address'].create({
            'partner_id': saved.id,
            'street': 'Calle Sin Compania',
            'municipality_id': mun_a.id,
            'neighborhood_id': nbh_a.id,
            'state': 'Habana',
        })

        company_partner = self.env['res.partner'].create({
            'name': 'Cliente Compania B',
            'company_id': self.company_b.id,
        })
        found_b = self.env['order_bridge.municipality'].search(
            self._eval_address_domain(mun_domain, company_partner.company_id.id),
        )
        self.assertIn(mun_b, found_b)
        self.assertNotIn(mun_a, found_b)
        with self.assertRaises(ValidationError):
            self.env['order_bridge.partner_address'].create({
                'partner_id': company_partner.id,
                'street': 'Calle B',
                'municipality_id': mun_a.id,
                'neighborhood_id': nbh_a.id,
                'state': 'Habana',
            })

    def test_same_name_allowed_in_two_companies(self):
        self.env['order_bridge.municipality'].create({
            'name': 'Centro',
            'company_id': self.company_a.id,
        })
        other = self.env['order_bridge.municipality'].create({
            'name': 'Centro',
            'company_id': self.company_b.id,
        })
        self.assertEqual(other.company_id, self.company_b)

    def test_unlink_unused_and_deactivate_when_used(self):
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Libre',
            'company_id': self.company_a.id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Libre',
            'municipality_id': mun.id,
        })
        nbh.unlink()
        mun.unlink()

        mun_used = self.env['order_bridge.municipality'].create({
            'name': 'Mun Usado',
            'company_id': self.company_a.id,
        })
        nbh_used = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Usado',
            'municipality_id': mun_used.id,
        })
        partner = self.env['res.partner'].create({
            'name': 'Cliente Mun',
            'company_id': self.company_a.id,
        })
        self.env['order_bridge.partner_address'].create({
            'partner_id': partner.id,
            'street': 'Calle 1',
            'municipality_id': mun_used.id,
            'neighborhood_id': nbh_used.id,
            'state': 'Habana',
        })
        with self.assertRaises(UserError):
            nbh_used.unlink()
        nbh_used.active = False
        self.assertFalse(nbh_used.active)
        with self.assertRaises(UserError):
            mun_used.unlink()
        mun_used.active = False
        self.assertFalse(mun_used.active)

    def _drop_company_not_null(self):
        self.env.cr.execute(
            'ALTER TABLE order_bridge_municipality ALTER COLUMN company_id DROP NOT NULL'
        )
        self.env.cr.execute(
            'ALTER TABLE order_bridge_neighborhood ALTER COLUMN company_id DROP NOT NULL'
        )

    def _insert_address(self, partner, mun_id, nbh_id, street='Calle Mig'):
        self.env.cr.execute(
            """
            INSERT INTO order_bridge_partner_address
                (partner_id, street, municipality_id, neighborhood_id, state,
                 create_uid, write_uid, create_date, write_date)
            VALUES (%s, %s, %s, %s, 'Habana', 1, 1, NOW(), NOW())
            """,
            (partner.id, street, mun_id, nbh_id),
        )

    def test_migrate_copies_global_rows_and_remaps_address(self):
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Global Mig',
            'company_id': self.company_a.id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Global Mig',
            'municipality_id': mun.id,
        })
        partner = self.env['res.partner'].create({
            'name': 'Cliente Mig',
            'company_id': self.company_b.id,
        })
        catalog_id = catalog_company_id(self.env)
        # Bypass company constraint to simulate a legacy global catalog.
        self._drop_company_not_null()
        self.env.cr.execute(
            'UPDATE order_bridge_municipality SET company_id = NULL WHERE id = %s',
            (mun.id,),
        )
        self.env.cr.execute(
            'UPDATE order_bridge_neighborhood SET company_id = NULL WHERE id = %s',
            (nbh.id,),
        )
        self.env.invalidate_all()
        self._insert_address(partner, mun.id, nbh.id)

        migrate_municipalities_to_companies(self.env)

        Municipality = self.env['order_bridge.municipality'].sudo()
        origin = Municipality.browse(mun.id)
        self.assertTrue(origin.exists())
        self.assertEqual(origin.company_id.id, catalog_id)
        copy_a = Municipality.search([
            ('name', '=', 'Mun Global Mig'),
            ('company_id', '=', self.company_a.id),
        ])
        copy_b = Municipality.search([
            ('name', '=', 'Mun Global Mig'),
            ('company_id', '=', self.company_b.id),
        ])
        self.assertEqual(len(copy_a), 1)
        self.assertEqual(len(copy_b), 1)
        addr = self.env['order_bridge.partner_address'].sudo().search([
            ('partner_id', '=', partner.id),
        ])
        self.assertEqual(addr.municipality_id, copy_b)
        self.assertEqual(addr.neighborhood_id.company_id, self.company_b)
        self.assertEqual(addr.neighborhood_id.name, 'Bar Global Mig')
        self.assertNotEqual(addr.neighborhood_id.id, nbh.id)

        migrate_municipalities_to_companies(self.env)
        self.assertTrue(Municipality.browse(mun.id).exists())
        self.assertEqual(
            Municipality.search_count([('name', '=', 'Mun Global Mig')]),
            self.env['res.company'].search_count([]),
        )

    def test_migrate_init_column_keeps_origin_and_remaps_other_company(self):
        catalog_id = catalog_company_id(self.env)
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Init Column',
            'company_id': catalog_id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Init Column',
            'municipality_id': mun.id,
        })
        partner = self.env['res.partner'].create({
            'name': 'Cliente Init Column',
            'company_id': self.company_b.id,
        })
        snapshot_origin_catalog(self.env.cr)
        self._drop_company_not_null()
        # Simulate _init_column: municipalities already stamped, neighborhoods still NULL.
        self.env.cr.execute(
            'UPDATE order_bridge_municipality SET company_id = %s WHERE id = %s',
            (catalog_id, mun.id),
        )
        self.env.cr.execute(
            'UPDATE order_bridge_neighborhood SET company_id = NULL WHERE id = %s',
            (nbh.id,),
        )
        self.env.invalidate_all()
        self._insert_address(partner, mun.id, nbh.id, street='Calle Init')

        migrate_municipalities_to_companies(self.env)

        Municipality = self.env['order_bridge.municipality'].sudo()
        origin = Municipality.browse(mun.id)
        self.assertTrue(origin.exists())
        self.assertEqual(origin.company_id.id, catalog_id)
        copy_b = Municipality.search([
            ('name', '=', 'Mun Init Column'),
            ('company_id', '=', self.company_b.id),
        ])
        self.assertEqual(len(copy_b), 1)
        addr = self.env['order_bridge.partner_address'].sudo().search([
            ('partner_id', '=', partner.id),
        ])
        self.assertEqual(addr.municipality_id, copy_b)
        self.assertEqual(addr.neighborhood_id.company_id, self.company_b)
        self.assertEqual(addr.neighborhood_id.name, 'Bar Init Column')
        self.assertTrue(
            self.env['order_bridge.neighborhood'].sudo().browse(nbh.id).exists()
        )

    def test_repair_copies_only_when_foreign_keys_cross_company(self):
        catalog_id = catalog_company_id(self.env)
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Repair Cross',
            'company_id': catalog_id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Repair Cross',
            'municipality_id': mun.id,
        })
        partner = self.env['res.partner'].create({
            'name': 'Cliente Repair',
            'company_id': self.company_b.id,
        })
        self._drop_company_not_null()
        self.env.invalidate_all()
        self._insert_address(partner, mun.id, nbh.id, street='Calle Repair')

        repair_municipality_companies(self.env)

        copy_b = self.env['order_bridge.municipality'].sudo().search([
            ('name', '=', 'Mun Repair Cross'),
            ('company_id', '=', self.company_b.id),
        ])
        self.assertEqual(len(copy_b), 1)
        addr = self.env['order_bridge.partner_address'].sudo().search([
            ('partner_id', '=', partner.id),
        ])
        self.assertEqual(addr.municipality_id, copy_b)
        self.assertTrue(
            self.env['order_bridge.municipality'].sudo().browse(mun.id).exists()
        )
        repair_municipality_companies(self.env)
        self.assertEqual(
            self.env['order_bridge.municipality'].sudo().search_count([
                ('name', '=', 'Mun Repair Cross'),
                ('company_id', '=', self.company_b.id),
            ]),
            1,
        )


@tagged('post_install', '-at_install')
class TestMunicipalityCompanyApi(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('es_ES')
        cls.company_a = cls.env.company
        if not cls.company_a.order_bridge_slug:
            cls.company_a.order_bridge_slug = 'mun-api-main'
        cls.company_b = cls.env['res.company'].create({
            'name': 'Mun API Co B',
            'order_bridge_slug': 'mun-api-co-b',
        })

    def test_municipalities_filtered_by_slug(self):
        mun_a = self.env['order_bridge.municipality'].create({
            'name': 'Mun Solo A',
            'company_id': self.company_a.id,
        })
        self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Solo A',
            'municipality_id': mun_a.id,
        })
        mun_b = self.env['order_bridge.municipality'].create({
            'name': 'Mun Solo B',
            'company_id': self.company_b.id,
        })
        self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Solo B',
            'municipality_id': mun_b.id,
        })
        try:
            res_a = self.url_open(
                '/api/order_bridge/municipalities',
                headers={'X-Company-Slug': self.company_a.order_bridge_slug},
                timeout=60,
            )
            self.assertEqual(res_a.status_code, 200, res_a.text)
            names_a = [row['name'] for row in json.loads(res_a.text).get('items', [])]
            self.assertIn('Mun Solo A', names_a)
            self.assertNotIn('Mun Solo B', names_a)

            res_b = self.url_open(
                '/api/order_bridge/municipalities?company_slug=mun-api-co-b',
                timeout=60,
            )
            self.assertEqual(res_b.status_code, 200, res_b.text)
            names_b = [row['name'] for row in json.loads(res_b.text).get('items', [])]
            self.assertIn('Mun Solo B', names_b)
            self.assertNotIn('Mun Solo A', names_b)
        finally:
            self.company_b.active = False

    def test_profile_rejects_other_company_location(self):
        mun_b = self.env['order_bridge.municipality'].create({
            'name': 'Mun Perfil B',
            'company_id': self.company_b.id,
        })
        nbh_b = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Perfil B',
            'municipality_id': mun_b.id,
        })
        key = str(uuid.uuid4())
        self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({
                'phone': '60012121',
                'device_key': key,
                'company_slug': self.company_a.order_bridge_slug,
            }),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        res = self.url_open(
            '/api/order_bridge/profile',
            data=json.dumps({
                'name': 'Cliente A',
                'address': {
                    'street': 'Calle A',
                    'municipality_id': mun_b.id,
                    'neighborhood_id': nbh_b.id,
                    'state': 'Habana',
                },
            }),
            headers={
                'Authorization': f'Bearer {key}',
                'Content-Type': 'application/json',
            },
            timeout=60,
            method='PUT',
        )
        self.assertEqual(res.status_code, 400, res.text)

    def test_apk_reads_address_of_odoo_customer(self):
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Cliente Odoo',
            'company_id': self.company_a.id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Cliente Odoo',
            'municipality_id': mun.id,
        })
        phone = '60044556'
        partner = self.env['res.partner'].create({
            'name': 'Cliente Odoo APK',
            'phone': phone,
            'company_id': self.company_a.id,
        })
        if self.env['ir.module.module'].search_count([
            ('name', '=', 'company_onboarding'),
            ('state', '=', 'installed'),
        ]):
            # Multi-tenant only reuses contacts that already belong to the company.
            self.assertEqual(partner.company_id, self.company_a)
        else:
            self.env.cr.execute(
                'UPDATE res_partner SET company_id = NULL WHERE id = %s',
                (partner.id,),
            )
            partner.invalidate_recordset(['company_id'])
            self.assertFalse(partner.company_id)
        self.env['order_bridge.partner_address'].create({
            'partner_id': partner.id,
            'street': 'Calle Odoo 1',
            'municipality_id': mun.id,
            'neighborhood_id': nbh.id,
            'state': 'Habana',
        })
        key = str(uuid.uuid4())
        register = self.url_open(
            '/api/order_bridge/register',
            data=json.dumps({
                'phone': phone,
                'device_key': key,
                'company_slug': self.company_a.order_bridge_slug,
            }),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        self.assertEqual(register.status_code, 200, register.text)
        self.assertEqual(json.loads(register.text).get('partner_id'), partner.id)

        municipalities = self.url_open(
            '/api/order_bridge/municipalities',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(municipalities.status_code, 200, municipalities.text)
        row = next(
            (
                item for item in json.loads(municipalities.text).get('items', [])
                if item['id'] == mun.id
            ),
            None,
        )
        self.assertTrue(row, municipalities.text)
        self.assertEqual(row['name'], 'Mun Cliente Odoo')
        self.assertEqual(
            [(n['id'], n['name']) for n in row['neighborhoods']],
            [(nbh.id, 'Bar Cliente Odoo')],
        )

        profile = self.url_open(
            '/api/order_bridge/profile',
            headers={'Authorization': f'Bearer {key}'},
            timeout=60,
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        address = json.loads(profile.text).get('address') or {}
        self.assertEqual(address.get('street'), 'Calle Odoo 1')
        self.assertEqual(address.get('municipality_id'), mun.id)
        self.assertEqual(address.get('municipality_name'), 'Mun Cliente Odoo')
        self.assertEqual(address.get('neighborhood_id'), nbh.id)
        self.assertEqual(address.get('neighborhood_name'), 'Bar Cliente Odoo')


@tagged('post_install', '-at_install')
class TestMunicipalityCompanySingleTenantMigrate(TransactionCase):
    def _drop_company_not_null(self):
        self.env.cr.execute(
            'ALTER TABLE order_bridge_municipality ALTER COLUMN company_id DROP NOT NULL'
        )
        self.env.cr.execute(
            'ALTER TABLE order_bridge_neighborhood ALTER COLUMN company_id DROP NOT NULL'
        )

    def test_migrate_keeps_origin_ids_for_catalog_company(self):
        catalog_id = catalog_company_id(self.env)
        catalog = self.env['res.company'].browse(catalog_id)
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Single Tenant',
            'company_id': catalog.id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Single Tenant',
            'municipality_id': mun.id,
        })
        partner = self.env['res.partner'].create({
            'name': 'Cliente Single Tenant',
            'company_id': catalog.id,
        })
        snapshot_origin_catalog(self.env.cr)
        self._drop_company_not_null()
        self.env.cr.execute(
            'UPDATE order_bridge_municipality SET company_id = %s WHERE id = %s',
            (catalog.id, mun.id),
        )
        self.env.cr.execute(
            'UPDATE order_bridge_neighborhood SET company_id = NULL WHERE id = %s',
            (nbh.id,),
        )
        self.env.invalidate_all()
        self.env.cr.execute(
            """
            INSERT INTO order_bridge_partner_address
                (partner_id, street, municipality_id, neighborhood_id, state,
                 create_uid, write_uid, create_date, write_date)
            VALUES (%s, 'Calle Single', %s, %s, 'Habana', 1, 1, NOW(), NOW())
            """,
            (partner.id, mun.id, nbh.id),
        )
        order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'company_id': catalog.id,
        })
        self.env.cr.execute(
            """
            INSERT INTO order_bridge_order_address_snapshot
                (sale_order_id, street, municipality_id, neighborhood_id, state,
                 create_uid, write_uid, create_date, write_date)
            VALUES (%s, 'Calle Single', %s, %s, 'Habana', 1, 1, NOW(), NOW())
            """,
            (order.id, mun.id, nbh.id),
        )

        mun_count_before = self.env['order_bridge.municipality'].sudo().search_count([])
        nbh_count_before = self.env['order_bridge.neighborhood'].sudo().search_count([])
        company_count = self.env['res.company'].search_count([])

        migrate_municipalities_to_companies(self.env)

        origin_mun = self.env['order_bridge.municipality'].sudo().browse(mun.id)
        origin_nbh = self.env['order_bridge.neighborhood'].sudo().browse(nbh.id)
        self.assertTrue(origin_mun.exists())
        self.assertTrue(origin_nbh.exists())
        self.assertEqual(origin_mun.company_id.id, catalog.id)
        self.assertEqual(origin_nbh.company_id.id, catalog.id)
        addr = self.env['order_bridge.partner_address'].sudo().search([
            ('partner_id', '=', partner.id),
        ])
        self.assertEqual(addr.municipality_id.id, mun.id)
        self.assertEqual(addr.neighborhood_id.id, nbh.id)
        self.env.cr.execute(
            """
            SELECT municipality_id, neighborhood_id
              FROM order_bridge_order_address_snapshot
             WHERE sale_order_id = %s
            """,
            (order.id,),
        )
        snap_mun_id, snap_nbh_id = self.env.cr.fetchone()
        self.assertEqual(snap_mun_id, mun.id)
        self.assertEqual(snap_nbh_id, nbh.id)
        if company_count == 1:
            self.assertEqual(
                self.env['order_bridge.municipality'].sudo().search_count([]),
                mun_count_before,
            )
            self.assertEqual(
                self.env['order_bridge.neighborhood'].sudo().search_count([]),
                nbh_count_before,
            )

        migrate_municipalities_to_companies(self.env)
        self.assertEqual(
            self.env['order_bridge.partner_address'].sudo().search([
                ('partner_id', '=', partner.id),
            ]).municipality_id.id,
            mun.id,
        )

    def test_migrate_keeps_unused_catalog_rows(self):
        catalog_id = catalog_company_id(self.env)
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Unused Catalog',
            'company_id': catalog_id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Unused Catalog',
            'municipality_id': mun.id,
        })
        snapshot_origin_catalog(self.env.cr)
        self._drop_company_not_null()
        self.env.cr.execute(
            'UPDATE order_bridge_neighborhood SET company_id = NULL WHERE id = %s',
            (nbh.id,),
        )
        self.env.invalidate_all()

        migrate_municipalities_to_companies(self.env)

        self.assertTrue(
            self.env['order_bridge.municipality'].sudo().browse(mun.id).exists()
        )
        self.assertTrue(
            self.env['order_bridge.neighborhood'].sudo().browse(nbh.id).exists()
        )
        self.assertEqual(
            self.env['order_bridge.neighborhood'].sudo().browse(nbh.id).company_id.id,
            catalog_id,
        )

    def test_repair_noop_when_single_company_catalog_is_consistent(self):
        catalog_id = catalog_company_id(self.env)
        mun = self.env['order_bridge.municipality'].create({
            'name': 'Mun Repair Noop',
            'company_id': catalog_id,
        })
        nbh = self.env['order_bridge.neighborhood'].create({
            'name': 'Bar Repair Noop',
            'municipality_id': mun.id,
        })
        mun_ids_before = set(
            self.env['order_bridge.municipality'].sudo().search([]).ids
        )
        repair_municipality_companies(self.env)
        self.assertEqual(
            set(self.env['order_bridge.municipality'].sudo().search([]).ids),
            mun_ids_before,
        )
        self.assertTrue(
            self.env['order_bridge.neighborhood'].sudo().browse(nbh.id).exists()
        )
        self.assertEqual(mun.company_id.id, catalog_id)
