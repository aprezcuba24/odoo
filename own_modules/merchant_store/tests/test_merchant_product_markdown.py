# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.misc import formatLang


@tagged('post_install', '-at_install')
class TestMerchantProductMarkdown(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.merchant_pizza = cls.env['merchant_store.merchant'].create({
            'name': 'Pizzería Central',
            'company_id': cls.company.id,
        })
        cls.merchant_bakery = cls.env['merchant_store.merchant'].create({
            'name': 'Dulcería Ana',
            'company_id': cls.company.id,
        })
        cls.prod_pizza = cls.env['product.template'].create({
            'name': 'Pizza familiar',
            'list_price': 12.0,
            'merchant_id': cls.merchant_pizza.id,
        })
        cls.prod_calzone = cls.env['product.template'].create({
            'name': 'Calzone',
            'list_price': 10.0,
            'merchant_id': cls.merchant_pizza.id,
        })
        cls.prod_cake = cls.env['product.template'].create({
            'name': 'Cake',
            'list_price': 1500.0,
            'merchant_id': cls.merchant_bakery.id,
        })
        cls.prod_non_merchant = cls.env['product.template'].create({
            'name': 'Producto interno',
            'list_price': 5.0,
        })

    def test_markdown_groups_by_merchant_and_formats_whatsapp(self):
        products = self.prod_pizza | self.prod_cake | self.prod_calzone
        text = products._merchant_store_products_markdown()

        blocks = text.split('\n\n')
        self.assertEqual(len(blocks), 3)
        self.assertEqual(blocks[0], '📣 *PRODUCTOS DE LA COMUNIDAD*')

        bakery_lines = blocks[1].splitlines()
        self.assertEqual(bakery_lines[0], '*Dulcería Ana*')
        self.assertTrue(bakery_lines[1].startswith('👉 Cake  💰 '))
        self.assertIn('1', bakery_lines[1])
        self.assertIn('500', bakery_lines[1])

        pizza_lines = blocks[2].splitlines()
        self.assertEqual(pizza_lines[0], '*Pizzería Central*')
        self.assertTrue(pizza_lines[1].startswith('👉 Calzone  💰 '))
        self.assertIn('10', pizza_lines[1])
        self.assertTrue(pizza_lines[2].startswith('👉 Pizza familiar  💰 '))
        self.assertIn('12', pizza_lines[2])

        self.assertNotIn('**', text)

    def test_copy_action_returns_clipboard_client_action(self):
        products = self.prod_calzone | self.prod_cake
        action = products.action_merchant_store_copy_products_markdown()

        self.assertEqual(action['type'], 'ir.actions.client')
        self.assertEqual(action['tag'], 'order_bridge.copy_to_clipboard')
        self.assertIn('*Dulcería Ana*', action['params']['text'])
        self.assertIn('*Pizzería Central*', action['params']['text'])
        self.assertIn('👉 Calzone  💰 ', action['params']['text'])

    def test_copy_action_raises_when_no_merchant_products(self):
        with self.assertRaises(UserError):
            self.prod_non_merchant.action_merchant_store_copy_products_markdown()

    def test_markdown_keeps_price_decimals(self):
        product = self.env['product.template'].create({
            'name': 'Queso a granel',
            'list_price': 6.8,
            'merchant_id': self.merchant_pizza.id,
        })
        text = product._merchant_store_products_markdown()
        currency = product.price_currency_id or product.currency_id
        price = formatLang(self.env, product.list_price, currency_obj=currency)
        rounded = formatLang(self.env, product.list_price, digits=0, grouping=False)

        self.assertIn(f'👉 Queso a granel  💰 {price}', text)
        self.assertNotEqual(price, rounded)
        self.assertNotIn(f'👉 Queso a granel  💰 {rounded}', text)
