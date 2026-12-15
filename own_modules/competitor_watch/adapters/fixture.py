# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .base import BaseAdapter
from .registry import register_adapter


@register_adapter
class FixtureAdapter(BaseAdapter):
    """Fixed offers, no network. Declares no required metadata keys."""

    code = 'fixture'
    required_metadata_keys = ()

    def fetch_offers(self, site):
        base_url = (site.url or '').rstrip('/')
        return [
            {
                'name': 'Arroz 1 kg',
                'price': 1.50,
                'currency': 'CUP',
                'external_id': 'fix-arroz',
                'url': f'{base_url}/p/fix-arroz',
                'barcode': '8500000000017',
            },
            {
                'name': 'Aceite 1 L',
                'price': 3.25,
                'currency': 'CUP',
                'external_id': 'fix-aceite',
                'url': f'{base_url}/p/fix-aceite',
                'barcode': False,
            },
        ]
