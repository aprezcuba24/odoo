# Part of Odoo. See LICENSE file for full copyright and licensing details.

import uuid
from unittest.mock import MagicMock, patch

from odoo import Command
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompetitorWatchCategories(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        suffix = uuid.uuid4().hex[:8]
        cls.company = cls.env['res.company'].create({'name': f'Competitor Cat Co {suffix}'})
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.user = Users.create({
            'name': 'Competitor Cat User',
            'login': f'competitor_cat_user_{suffix}',
            'password': 'competitor_cat_user',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([
                cls.env.ref('base.group_user').id,
                cls.env.ref('competitor_watch.group_competitor_watch_user').id,
            ])],
        })
        cls.match_category_name = f'Granos Watch Cat {suffix}'
        cls.categ_match = cls.env['product.category'].create({
            'name': cls.match_category_name,
        })
        cls.categ_otros = cls.env['product.category'].create({
            'name': f'Otros Watch Cat {suffix}',
        })
        cls.product_arroz = cls.env['product.product'].with_company(cls.company).create({
            'name': 'Arroz propio',
            'list_price': 2.0,
            'standard_price': 1.0,
            'company_id': cls.company.id,
            'categ_id': cls.categ_match.id,
            'barcode': '8500000000017',
        })
        cls.product_extra = cls.env['product.product'].with_company(cls.company).create({
            'name': 'Extra propio',
            'list_price': 5.0,
            'company_id': cls.company.id,
            'categ_id': cls.categ_otros.id,
        })
        cls.site = cls.env['competitor_watch.site'].create({
            'name': 'Fixture Cat Store',
            'url': 'https://fixture-cat.ejemplo.com',
            'adapter_code': 'fixture',
            'company_id': cls.company.id,
        })

    def test_fixture_run_totals_and_category_rows(self):
        action = self.site.with_user(self.user).with_company(self.company).action_launch()
        report = self.env['competitor_watch.report'].browse(action['res_id'])
        self.assertEqual(report.state, 'done')
        self.assertEqual(report.offer_count, 2)
        expected_own = self.env['product.product'].search_count(
            self.env['competitor_watch.equivalence']._eligible_product_domain(self.company)
        )
        self.assertEqual(report.own_product_count, expected_own)
        self.assertGreaterEqual(report.own_product_count, 2)

        by_name = {row.competitor_category_name: row for row in report.category_summary_ids}
        self.assertEqual(set(by_name), {'Granos', 'Aceites'})
        self.assertEqual(by_name['Granos'].competitor_count, 1)
        self.assertEqual(by_name['Aceites'].competitor_count, 1)
        self.assertEqual(by_name['Aceites'].match_state, 'unmatched')

        arroz = report.offer_ids.filtered(lambda o: o.external_id == 'fix-arroz')
        self.assertEqual(arroz.category_name, 'Granos')
        self.assertEqual(arroz.category_external_id, 'fix-granos')

    def test_elyerro_maps_category_and_matches_unique_name(self):
        site = self.env['competitor_watch.site'].create({
            'name': 'El Yerro Cat',
            'url': 'https://elyerromenu.com/b/l-and-g-bodegon',
            'adapter_code': 'elyerro',
            'company_id': self.company.id,
            'metadata': {'business_slug': 'l-and-g-bodegon'},
        })
        payload = {
            'catalogue': {'currency': 'CUP', 'slug': 'l-and-g-bodegon'},
            'products': {
                'categories': [
                    {
                        '_id': 'cat-granos',
                        'category': self.match_category_name,
                        'slug': 'granos',
                    },
                ],
                'products': [
                    {
                        '_id': 'p1',
                        'name': 'Arroz 1 kg',
                        'slug': 'arroz-1-kg',
                        'price': 1500,
                        'offerPrice': 0,
                        'inOffer': False,
                        'soldOut': False,
                        'category': 'cat-granos',
                    },
                ],
            },
        }
        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response
            action = site.with_user(self.user).with_company(self.company).action_launch()

        report = self.env['competitor_watch.report'].browse(action['res_id'])
        self.assertEqual(report.state, 'done')
        offer = report.offer_ids
        self.assertEqual(len(offer), 1)
        self.assertEqual(offer.category_external_id, 'cat-granos')
        self.assertEqual(offer.category_name, self.match_category_name)
        row = report.category_summary_ids
        self.assertEqual(len(row), 1)
        self.assertEqual(row.match_state, 'matched')
        self.assertEqual(row.own_categ_id, self.categ_match)
        self.assertEqual(row.own_count, 1)
