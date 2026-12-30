# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.company_onboarding.hooks import backfill_product_company_ids
from odoo.addons.company_onboarding.wizards.company_onboarding_wizard import (
    TENANT_GROUP_XMLIDS,
)


@tagged('post_install', '-at_install')
class TestProductCompanyIsolation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company'].sudo()
        cls.main_company = cls.env.ref('base.main_company')
        cls.company_a = Company.create({
            'name': 'Isolation Shop A',
            'order_bridge_slug': 'iso-shop-a',
        })
        cls.company_b = Company.create({
            'name': 'Isolation Shop B',
            'order_bridge_slug': 'iso-shop-b',
        })
        group_ids = []
        for xid in TENANT_GROUP_XMLIDS:
            group = cls.env.ref(xid, raise_if_not_found=False)
            if group:
                group_ids.append(group.id)
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.user_a = Users.sudo().create({
            'name': 'Shop A Owner',
            'login': 'iso_shop_a_owner',
            'password': 'iso_shop_a_owner',
            'company_id': cls.company_a.id,
            'company_ids': [(6, 0, [cls.company_a.id])],
            'group_ids': [(6, 0, group_ids)],
        })
        cls.user_b = Users.sudo().create({
            'name': 'Shop B Owner',
            'login': 'iso_shop_b_owner',
            'password': 'iso_shop_b_owner',
            'company_id': cls.company_b.id,
            'company_ids': [(6, 0, [cls.company_b.id])],
            'group_ids': [(6, 0, group_ids)],
        })
        Product = cls.env['product.template'].sudo()
        cls.product_main = Product.with_company(cls.main_company).create({
            'name': 'Producto compañía principal',
            'company_id': cls.main_company.id,
            'sale_ok': True,
            'order_bridge_visible': True,
        })
        cls.product_a = Product.with_company(cls.company_a).create({
            'name': 'Producto tienda A',
            'company_id': cls.company_a.id,
            'sale_ok': True,
            'order_bridge_visible': True,
        })
        cls.product_b = Product.with_company(cls.company_b).create({
            'name': 'Producto tienda B',
            'company_id': cls.company_b.id,
            'sale_ok': True,
            'order_bridge_visible': True,
        })

    def _templates_as(self, user, company):
        return self.env['product.template'].with_user(user).with_company(company)

    def test_tenant_create_sets_company_id(self):
        product = self._templates_as(self.user_a, self.company_a).create({
            'name': 'Producto sin compañía explícita',
        })
        self.assertEqual(product.company_id, self.company_a)

    def test_tenant_cannot_see_other_companies_products(self):
        templates_a = self._templates_as(self.user_a, self.company_a)
        self.assertTrue(templates_a.search([('id', '=', self.product_a.id)]))
        self.assertFalse(templates_a.search([('id', '=', self.product_main.id)]))
        self.assertFalse(templates_a.search([('id', '=', self.product_b.id)]))

        templates_b = self._templates_as(self.user_b, self.company_b)
        self.assertTrue(templates_b.search([('id', '=', self.product_b.id)]))
        self.assertFalse(templates_b.search([('id', '=', self.product_a.id)]))
        self.assertFalse(templates_b.search([('id', '=', self.product_main.id)]))

    def test_admin_without_tenant_company_cannot_see_tenant_products(self):
        admin = self.env.ref('base.user_admin')
        admin.invalidate_recordset(['company_ids'])
        self.assertNotIn(self.company_a, admin.company_ids)
        self.assertNotIn(self.company_b, admin.company_ids)
        templates_admin = self._templates_as(admin, self.main_company)
        self.assertFalse(templates_admin.search([('id', '=', self.product_a.id)]))
        self.assertFalse(templates_admin.search([('id', '=', self.product_b.id)]))
        self.assertTrue(templates_admin.search([('id', '=', self.product_main.id)]))

    def test_order_bridge_catalog_domain_excludes_other_company(self):
        variant_a = self.product_a.product_variant_id
        found_in_a = self.env['product.product'].sudo().search(
            self.company_a._order_bridge_product_domain() + [('id', '=', variant_a.id)],
        )
        found_in_b = self.env['product.product'].sudo().search(
            self.company_b._order_bridge_product_domain() + [('id', '=', variant_a.id)],
        )
        self.assertEqual(found_in_a, variant_a)
        self.assertFalse(found_in_b)

    def test_order_bridge_catalog_domain_excludes_merchant_products(self):
        if 'merchant_id' not in self.env['product.template']._fields:
            self.skipTest('merchant_store not installed')
        Merchant = self.env['merchant_store.merchant'].sudo()
        merchant = Merchant.create({
            'name': 'Isolation Merchant A',
            'company_id': self.company_a.id,
        })
        merchant_product = self.env['product.template'].sudo().with_company(self.company_a).create({
            'name': 'Producto comerciante A',
            'merchant_id': merchant.id,
            'sale_ok': True,
        })
        self.env.cr.execute(
            'UPDATE product_template SET order_bridge_visible = TRUE WHERE id = %s',
            (merchant_product.id,),
        )
        merchant_product.invalidate_recordset(['order_bridge_visible'])

        domain = self.company_a._order_bridge_product_domain()
        self.assertIn(('product_tmpl_id.company_id', '=', self.company_a.id), domain)
        self.assertIn(('product_tmpl_id.merchant_id', '=', False), domain)
        found = self.env['product.product'].sudo().search(
            domain + [('product_tmpl_id', '=', merchant_product.id)],
        )
        self.assertFalse(found)
        found_own = self.env['product.product'].sudo().search(
            domain + [('product_tmpl_id', '=', self.product_a.id)],
        )
        self.assertEqual(found_own, self.product_a.product_variant_id)

    def test_tenant_category_is_isolated_system_category_stays_shared(self):
        categ_a = self.env['product.category'].sudo().with_company(self.company_a).create({
            'name': 'Categoría solo A',
        })
        self.assertEqual(categ_a.company_id, self.company_a)
        categs_b = self.env['product.category'].with_user(self.user_b).with_company(self.company_b)
        self.assertFalse(categs_b.search([('id', '=', categ_a.id)]))
        goods = self.env.ref('product.product_category_goods', raise_if_not_found=False)
        if goods and not goods.company_id:
            self.assertTrue(categs_b.search([('id', '=', goods.id)]))

    def test_shared_product_hidden_until_company_backfill(self):
        product = self.env['product.template'].sudo().create({
            'name': 'Producto sin compañía',
            'company_id': self.company_a.id,
            'sale_ok': True,
            'list_price': 10.0,
        })
        product.write({'company_id': False})
        variant = product.product_variant_id
        templates_a = self._templates_as(self.user_a, self.company_a)
        templates_b = self._templates_as(self.user_b, self.company_b)
        self.assertTrue(templates_a.search([('id', '=', product.id)]))
        self.assertTrue(templates_b.search([('id', '=', product.id)]))
        self.assertEqual(
            variant.with_user(self.user_a).with_company(self.company_a).type,
            product.type,
        )

        partner = self.env['res.partner'].sudo().create({
            'name': 'Cliente backfill producto',
            'company_id': self.company_a.id,
        })
        order = self.env['sale.order'].sudo().with_company(self.company_a).create({
            'partner_id': partner.id,
            'company_id': self.company_a.id,
            'order_line': [(0, 0, {
                'product_id': variant.id,
                'product_uom_qty': 1,
            })],
        })
        backfill_product_company_ids(self.env)
        product.invalidate_recordset(['company_id'])
        self.assertEqual(product.company_id, self.company_a)
        self.assertTrue(templates_a.search([('id', '=', product.id)]))
        order.with_user(self.user_a).with_company(self.company_a).invalidate_recordset(
            ['expected_date'],
        )
        order.with_user(self.user_a).with_company(self.company_a).mapped('expected_date')
        self.assertFalse(templates_b.search([('id', '=', product.id)]))

    def test_system_tip_product_stays_shared_across_tenants(self):
        tip = self.env.ref('point_of_sale.product_product_tip', raise_if_not_found=False)
        if not tip:
            self.skipTest('point_of_sale tip product is missing')
        tip_tmpl = tip.product_tmpl_id
        tip_tmpl.sudo().write({'company_id': self.main_company.id})
        backfill_product_company_ids(self.env)
        tip_tmpl.invalidate_recordset(['company_id'])
        self.assertFalse(tip_tmpl.company_id)
        self.assertTrue(
            self._templates_as(self.user_a, self.company_a).search([('id', '=', tip_tmpl.id)]),
        )
        self.assertTrue(
            self._templates_as(self.user_b, self.company_b).search([('id', '=', tip_tmpl.id)]),
        )
        self.assertEqual(
            tip.with_user(self.user_a).with_company(self.company_a).type,
            tip_tmpl.type,
        )

    def test_product_sold_by_two_companies_is_not_assigned_to_one(self):
        product = self.env['product.template'].sudo().create({
            'name': 'Producto usado en dos tiendas',
            'company_id': self.company_a.id,
            'sale_ok': True,
            'list_price': 8.0,
        })
        product.write({'company_id': False})
        variant = product.product_variant_id
        partner_a = self.env['res.partner'].sudo().create({
            'name': 'Cliente A multi',
            'company_id': self.company_a.id,
        })
        partner_b = self.env['res.partner'].sudo().create({
            'name': 'Cliente B multi',
            'company_id': self.company_b.id,
        })
        self.env['sale.order'].sudo().with_company(self.company_a).create({
            'partner_id': partner_a.id,
            'company_id': self.company_a.id,
            'order_line': [(0, 0, {'product_id': variant.id, 'product_uom_qty': 1})],
        })
        self.env['sale.order'].sudo().with_company(self.company_b).create({
            'partner_id': partner_b.id,
            'company_id': self.company_b.id,
            'order_line': [(0, 0, {'product_id': variant.id, 'product_uom_qty': 1})],
        })
        backfill_product_company_ids(self.env)
        product.invalidate_recordset(['company_id'])
        self.assertFalse(product.company_id)
        self.assertTrue(
            self._templates_as(self.user_a, self.company_a).search([('id', '=', product.id)]),
        )
        self.assertTrue(
            self._templates_as(self.user_b, self.company_b).search([('id', '=', product.id)]),
        )

    def test_install_mode_keeps_empty_company_tenant_create_sets_company(self):
        xml_product = self.env['product.template'].sudo().with_context(
            install_mode=True,
        ).create({
            'name': 'Producto XML compartido',
        })
        self.assertFalse(xml_product.company_id)
        tenant_product = self._templates_as(self.user_a, self.company_a).create({
            'name': 'Producto creado por tenant',
        })
        self.assertEqual(tenant_product.company_id, self.company_a)
