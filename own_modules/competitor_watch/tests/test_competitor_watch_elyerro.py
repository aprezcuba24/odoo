# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import MagicMock, patch

import requests
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.competitor_watch.adapters.base import AdapterError
from odoo.addons.competitor_watch.adapters.elyerro import ElyerroAdapter
from odoo.addons.competitor_watch.adapters.registry import ADAPTERS, get_adapter


def _home_payload(products, currency='CUP'):
    return {
        'catalogue': {
            '_id': 'cat-1',
            'name': 'L&G BODEGÓN',
            'slug': 'l-and-g-bodegon',
            'currency': currency,
        },
        'products': {
            'products': products,
            'categories': [],
            'events': [],
        },
        'seller': {},
        'marquee': [],
    }


def _product(**overrides):
    data = {
        '_id': 'prod-1',
        'name': 'Arroz 1 kg',
        'slug': 'arroz-1-kg',
        'price': 1500,
        'offerPrice': 0,
        'inOffer': False,
        'soldOut': False,
    }
    data.update(overrides)
    return data


class _FakeSite:
    """Minimal stand-in for competitor_watch.site in adapter unit tests."""

    def __init__(self, metadata=None, url='https://elyerromenu.com/b/l-and-g-bodegon'):
        self.metadata = metadata
        self.url = url


@tagged('post_install', '-at_install')
class TestCompetitorWatchElyerro(TransactionCase):
    def test_adapter_registered(self):
        self.assertIn('elyerro', ADAPTERS)
        adapter = get_adapter('elyerro')
        self.assertIsInstance(adapter, ElyerroAdapter)
        self.assertEqual(adapter.required_metadata_keys, ('business_slug',))

    def test_fetch_builds_url_with_business_slug(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'l-and-g-bodegon'})
        payload = _home_payload([_product()])

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response

            offers = adapter.fetch_offers(site)

            mock_get.assert_called_once()
            args, kwargs = mock_get.call_args
            self.assertEqual(
                args[0],
                'https://elyerromenu.com/b/api/l-and-g-bodegon/home',
            )
            self.assertEqual(kwargs.get('params'), {'view': 'full'})
            self.assertEqual(kwargs.get('timeout'), 30)

        self.assertEqual(len(offers), 1)
        offer = offers[0]
        self.assertEqual(offer['external_id'], 'prod-1')
        self.assertEqual(offer['name'], 'Arroz 1 kg')
        self.assertAlmostEqual(offer['price'], 1500.0)
        self.assertEqual(offer['currency'], 'CUP')
        self.assertEqual(
            offer['url'],
            'https://elyerromenu.com/b/l-and-g-bodegon/product/arroz-1-kg',
        )
        self.assertNotIn('barcode', offer)
        self.assertFalse(offer.get('category_external_id'))
        self.assertFalse(offer.get('category_name'))

    def test_uses_offer_price_when_in_offer(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'l-and-g-bodegon'})
        payload = _home_payload([
            _product(
                _id='offer-1',
                name='Queso en oferta',
                slug='queso-oferta',
                price=3900,
                offerPrice=3000,
                inOffer=True,
            ),
        ])

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response
            offers = adapter.fetch_offers(site)

        self.assertEqual(len(offers), 1)
        self.assertAlmostEqual(offers[0]['price'], 3000.0)

    def test_currency_comes_from_catalogue(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'san-miguel-bodegon'})
        payload = _home_payload([_product(_id='usd-1')], currency='USD')

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response
            offers = adapter.fetch_offers(site)

        self.assertEqual(offers[0]['currency'], 'USD')

    def test_skips_sold_out_and_invalid_rows(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'l-and-g-bodegon'})
        payload = _home_payload([
            _product(_id='ok-1', name='Disponible', slug='disponible', price=100),
            _product(_id='sold-1', name='Agotado', slug='agotado', soldOut=True),
            _product(_id='', name='Sin id', slug='sin-id'),
            _product(_id='no-name', name='  ', slug='no-name'),
            _product(_id='bad-price', name='Precio malo', slug='bad-price', price='x'),
            'not-a-dict',
        ])

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response
            offers = adapter.fetch_offers(site)

        self.assertEqual([o['external_id'] for o in offers], ['ok-1'])

    def test_invalid_business_slug_raises(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': '../evil'})
        with self.assertRaises(AdapterError):
            adapter.fetch_offers(site)

    def test_http_error_raises(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'l-and-g-bodegon'})

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 404
            mock_get.return_value = response
            with self.assertRaises(AdapterError) as ctx:
                adapter.fetch_offers(site)
        self.assertIn('404', str(ctx.exception))

    def test_network_error_raises(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'l-and-g-bodegon'})

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get',
            side_effect=requests.ConnectionError('down'),
        ):
            with self.assertRaises(AdapterError) as ctx:
                adapter.fetch_offers(site)
        self.assertIn('red', str(ctx.exception).lower())

    def test_missing_currency_raises(self):
        adapter = ElyerroAdapter()
        site = _FakeSite(metadata={'business_slug': 'l-and-g-bodegon'})
        payload = _home_payload([_product()])
        payload['catalogue']['currency'] = ''

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response
            with self.assertRaises(AdapterError) as ctx:
                adapter.fetch_offers(site)
        self.assertIn('currency', str(ctx.exception).lower())

    def test_launch_with_mock_creates_done_report(self):
        site = self.env['competitor_watch.site'].create({
            'name': 'El Yerro L&G',
            'url': 'https://elyerromenu.com/b/l-and-g-bodegon',
            'adapter_code': 'elyerro',
            'company_id': self.env.company.id,
            'metadata': {'business_slug': 'l-and-g-bodegon'},
        })
        payload = _home_payload([
            _product(_id='lg-1', name='Aceite 1 L', slug='aceite-1-l', price=3200),
            _product(
                _id='lg-2',
                name='Queso oferta',
                slug='queso-oferta',
                price=3900,
                offerPrice=3000,
                inOffer=True,
            ),
            _product(_id='lg-3', name='Agotado', slug='agotado', soldOut=True),
        ])

        with patch(
            'odoo.addons.competitor_watch.adapters.elyerro.requests.get'
        ) as mock_get:
            response = MagicMock()
            response.status_code = 200
            response.json.return_value = payload
            mock_get.return_value = response
            action = site.action_launch()

        report = self.env['competitor_watch.report'].browse(action['res_id'])
        self.assertEqual(report.state, 'done')
        self.assertFalse(report.error_message)
        self.assertEqual(len(report.offer_ids), 2)
        by_ext = {o.external_id: o for o in report.offer_ids}
        self.assertAlmostEqual(by_ext['lg-1'].price, 3200.0)
        self.assertEqual(by_ext['lg-1'].currency, 'CUP')
        self.assertAlmostEqual(by_ext['lg-2'].price, 3000.0)
        self.assertEqual(
            by_ext['lg-1'].url,
            'https://elyerromenu.com/b/l-and-g-bodegon/product/aceite-1-l',
        )
