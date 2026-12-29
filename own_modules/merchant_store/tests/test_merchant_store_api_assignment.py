# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMerchantStoreApiAssignment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({
            'name': 'API Assignment Co A',
            'order_bridge_slug': 'api-assignment-co-a',
        })
        cls.company_b = Company.create({
            'name': 'API Assignment Co B',
            'order_bridge_slug': 'api-assignment-co-b',
        })
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('merchant_store.group_merchant_store_user')
        group_base = cls.env.ref('base.group_user')
        cls.staff_a = Users.create({
            'name': 'API Assignment Staff A',
            'login': 'api_assignment_staff_a',
            'password': 'api_assignment_staff_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        Merchant = cls.env['merchant_store.merchant']
        cls.merchant_a = Merchant.create({
            'name': 'Assignment Merchant A',
            'company_id': cls.company_a.id,
        })
        cls.merchant_a2 = Merchant.create({
            'name': 'Assignment Merchant A2',
            'company_id': cls.company_a.id,
        })
        cls.merchant_b = Merchant.create({
            'name': 'Assignment Merchant B',
            'company_id': cls.company_b.id,
        })
        cls.merchant_a_inactive = Merchant.create({
            'name': 'Assignment Merchant A Inactive',
            'company_id': cls.company_a.id,
            'active': False,
        })
        cls.merchant_b_inactive = Merchant.create({
            'name': 'Assignment Merchant B Inactive',
            'company_id': cls.company_b.id,
            'active': False,
        })

    def _api_users(self, staff, company):
        return self.env['res.users'].with_user(staff).with_company(company).with_context(
            merchant_store_api_user=True,
            no_reset_password=True,
        )

    def _create_api_user(self, login, merchants=None):
        vals = {
            'name': login,
            'login': login,
            'new_password': login,
        }
        if merchants is not None:
            vals['merchant_store_merchant_ids'] = [Command.set(merchants.ids)]
        return self._api_users(self.staff_a, self.company_a).create(vals)

    def test_staff_assigns_merchants_of_same_company(self):
        api_user = self._create_api_user(
            'responsable_asignado_a',
            self.merchant_a | self.merchant_a2,
        )
        api_user.invalidate_recordset()
        self.assertEqual(api_user.merchant_store_merchant_ids, self.merchant_a | self.merchant_a2)

        form = self.env.ref('merchant_store.view_merchant_store_api_user_form')
        self.assertIn('merchant_store_merchant_ids', form.arch)
        self.assertIn("('company_id', '=', company_id)", form.arch)

    def test_assigning_merchant_of_other_company_is_rejected(self):
        api_user = self._create_api_user('responsable_otra_compania')
        with self.assertRaises(ValidationError):
            api_user.with_user(self.staff_a).with_company(self.company_a).with_context(
                merchant_store_api_user=True,
            ).write({
                'merchant_store_merchant_ids': [Command.set([self.merchant_b.id])],
            })

    def test_non_api_user_cannot_receive_merchant_assignment(self):
        with self.assertRaises(ValidationError):
            self.staff_a.write({
                'merchant_store_merchant_ids': [Command.set([self.merchant_a.id])],
            })

    def test_api_user_reads_only_assigned_merchants(self):
        api_user = self._create_api_user('responsable_lectura_a', self.merchant_a)
        found = self.env['merchant_store.merchant'].with_user(api_user).with_company(
            self.company_a,
        ).search([])
        self.assertEqual(found, self.merchant_a)

        with self.assertRaises(AccessError):
            self.merchant_a2.with_user(api_user).with_company(self.company_a).read(['name'])

        staff_found = self.env['merchant_store.merchant'].with_user(self.staff_a).with_company(
            self.company_a,
        ).search([])
        self.assertIn(self.merchant_a, staff_found)
        self.assertIn(self.merchant_a2, staff_found)
        self.assertNotIn(self.merchant_b, staff_found)

    def test_api_user_without_assignment_reads_no_merchant(self):
        api_user = self._create_api_user('responsable_sin_comercio')
        found = self.env['merchant_store.merchant'].with_user(api_user).with_company(
            self.company_a,
        ).search([])
        self.assertFalse(found)

    def test_product_and_order_rules_exclude_unassigned_merchants(self):
        api_user = self._create_api_user('responsable_reglas_a', self.merchant_a)
        product_assigned = self.env['product.template'].with_company(self.company_a).create({
            'name': 'Producto asignado',
            'list_price': 10.0,
            'merchant_id': self.merchant_a.id,
            'sale_ok': True,
        })
        product_other = self.env['product.template'].with_company(self.company_a).create({
            'name': 'Producto otro comercio',
            'list_price': 12.0,
            'merchant_id': self.merchant_a2.id,
            'sale_ok': True,
        })
        own_product = self.env['product.template'].with_company(self.company_a).create({
            'name': 'Producto propio',
            'list_price': 8.0,
            'company_id': self.company_a.id,
            'sale_ok': True,
        })
        partner = self.env['res.partner'].create({
            'name': 'Cliente asignación',
            'company_id': self.company_a.id,
        })
        order_assigned = self.env['sale.order'].with_company(self.company_a).create({
            'partner_id': partner.id,
            'merchant_id': self.merchant_a.id,
            'order_line': [Command.create({
                'product_id': product_assigned.product_variant_id.id,
                'product_uom_qty': 1.0,
                'price_unit': product_assigned.list_price,
            })],
        })
        order_other = self.env['sale.order'].with_company(self.company_a).create({
            'partner_id': partner.id,
            'merchant_id': self.merchant_a2.id,
            'order_line': [Command.create({
                'product_id': product_other.product_variant_id.id,
                'product_uom_qty': 1.0,
                'price_unit': product_other.list_price,
            })],
        })

        Rule = self.env['ir.rule'].with_user(api_user).with_company(self.company_a)
        template_domain = Rule._compute_domain('product.template', 'read')
        variant_domain = Rule._compute_domain('product.product', 'read')
        order_domain = Rule._compute_domain('sale.order', 'read')
        line_domain = Rule._compute_domain('sale.order.line', 'read')

        templates = self.env['product.template'].sudo().search(template_domain)
        self.assertIn(product_assigned, templates)
        self.assertNotIn(product_other, templates)
        self.assertNotIn(own_product, templates)

        variants = self.env['product.product'].sudo().search(variant_domain)
        self.assertIn(product_assigned.product_variant_id, variants)
        self.assertNotIn(product_other.product_variant_id, variants)
        self.assertNotIn(own_product.product_variant_id, variants)

        orders = self.env['sale.order'].sudo().search(order_domain)
        self.assertIn(order_assigned, orders)
        self.assertNotIn(order_other, orders)

        lines = self.env['sale.order.line'].sudo().search(line_domain)
        self.assertIn(order_assigned.order_line, lines)
        self.assertNotIn(order_other.order_line, lines)

        for xmlid in (
            'merchant_store.merchant_store_product_template_api_rule',
            'merchant_store.merchant_store_product_product_api_rule',
            'merchant_store.merchant_store_sale_order_api_rule',
            'merchant_store.merchant_store_sale_order_line_api_rule',
        ):
            rule = self.env.ref(xmlid)
            self.assertFalse(rule['global'])
            self.assertIn(
                self.env.ref('merchant_store.group_merchant_store_api'),
                rule.groups,
            )

        self.assertTrue(template_domain)

    def test_staff_assigns_inactive_merchant_of_same_company(self):
        api_user = self._create_api_user(
            'responsable_comercio_inactivo',
            self.merchant_a_inactive,
        )
        api_user.invalidate_recordset()
        self.assertEqual(api_user.merchant_store_merchant_ids, self.merchant_a_inactive)
        labeled = self.merchant_a_inactive.with_context(
            merchant_store_show_inactive=True,
        )
        self.assertEqual(
            labeled.display_name,
            'Assignment Merchant A Inactive (deshabilitado)',
        )
        self.assertEqual(
            self.merchant_a_inactive.display_name,
            'Assignment Merchant A Inactive',
        )

        found = self.env['merchant_store.merchant'].with_user(api_user).with_company(
            self.company_a,
        ).with_context(active_test=False).search([])
        self.assertEqual(found, self.merchant_a_inactive)

    def test_assigning_inactive_merchant_of_other_company_is_rejected(self):
        api_user = self._create_api_user('responsable_inactivo_otra_compania')
        with self.assertRaises(ValidationError):
            api_user.with_user(self.staff_a).with_company(self.company_a).with_context(
                merchant_store_api_user=True,
            ).write({
                'merchant_store_merchant_ids': [Command.set([self.merchant_b_inactive.id])],
            })

    def test_product_rules_include_inactive_assigned_merchant(self):
        api_user = self._create_api_user(
            'responsable_reglas_inactivo',
            self.merchant_a_inactive,
        )
        product = self.env['product.template'].with_company(self.company_a).create({
            'name': 'Producto comercio inactivo',
            'list_price': 9.0,
            'merchant_id': self.merchant_a_inactive.id,
            'sale_ok': True,
        })
        rule = self.env['ir.rule'].with_user(api_user).with_company(self.company_a)
        template_domain = rule._compute_domain('product.template', 'read')
        templates = self.env['product.template'].sudo().search(template_domain)
        self.assertIn(product, templates)
