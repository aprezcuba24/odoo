# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .base import BaseAdapter
from .registry import register_adapter


@register_adapter
class FixtureAdapter(BaseAdapter):
    """Fixed offers, no network. Declares no required metadata keys."""

    code = 'fixture'
    label = 'Fixture (prueba)'
    required_metadata_keys = ()
    setup_help = (
        '<p><b>Fixture</b> no llama a la red: siempre devuelve dos ofertas de prueba '
        '(Arroz 1&nbsp;kg y Aceite 1&nbsp;L).</p>'
        '<ul>'
        '<li><b>URL</b>: cualquier dirección <code>http://</code> o <code>https://</code> '
        '(solo referencia; no se consulta).</li>'
        '<li><b>Metadatos</b>: déjelos vacíos. Este adaptador no exige claves.</li>'
        '</ul>'
    )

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
                'category_external_id': 'fix-granos',
                'category_name': 'Granos',
            },
            {
                'name': 'Aceite 1 L',
                'price': 3.25,
                'currency': 'CUP',
                'external_id': 'fix-aceite',
                'url': f'{base_url}/p/fix-aceite',
                'barcode': False,
                'category_external_id': 'fix-aceites',
                'category_name': 'Aceites',
            },
        ]
