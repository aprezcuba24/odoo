# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""El Yerro public catalog adapter.

Repeats the same GET the Nuxt frontend makes for a business home page:
``/b/api/{business_slug}/home?view=full``. One adapter for the marketplace;
each business is a separate site with ``business_slug`` in metadata.
"""

import re

import requests

from .base import AdapterError, BaseAdapter
from .registry import register_adapter

_BUSINESS_SLUG_RE = re.compile(r'^[a-z0-9-]+$')
_API_BASE = 'https://elyerromenu.com/b'
_PUBLIC_BASE = 'https://elyerromenu.com/b'
_REQUEST_TIMEOUT = 30


@register_adapter
class ElyerroAdapter(BaseAdapter):
    """Fetch offers from El Yerro's public home API for one business slug."""

    code = 'elyerro'
    label = 'El Yerro'
    required_metadata_keys = ('business_slug',)
    setup_help = (
        '<p><b>El Yerro</b> es un marketplace: cada negocio es un sitio distinto '
        'con el mismo adaptador.</p>'
        '<ul>'
        '<li><b>URL</b>: ficha pública del negocio, por ejemplo '
        '<code>https://elyerromenu.com/b/l-and-g-bodegon</code>.</li>'
        '<li><b>Metadatos</b> (JSON obligatorio): el slug del negocio, el segmento '
        'después de <code>/b/</code> en la URL. Ejemplo:</li>'
        '</ul>'
        '<pre>{"business_slug": "l-and-g-bodegon"}</pre>'
        '<p>Para otro negocio del mismo marketplace, cree otro sitio con su URL '
        'y el <code>business_slug</code> correspondiente.</p>'
    )

    def fetch_offers(self, site):
        metadata = site.metadata or {}
        business_slug = str(metadata.get('business_slug') or '').strip()
        if not _BUSINESS_SLUG_RE.fullmatch(business_slug):
            raise AdapterError(
                'business_slug inválido: solo se permiten letras minúsculas, '
                'dígitos y guiones.'
            )

        url = f'{_API_BASE}/api/{business_slug}/home'
        try:
            response = requests.get(
                url,
                params={'view': 'full'},
                timeout=_REQUEST_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise AdapterError(f'Error de red al consultar El Yerro: {exc}') from exc

        if response.status_code != 200:
            raise AdapterError(
                f'El Yerro respondió HTTP {response.status_code} para {business_slug}.'
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise AdapterError('La respuesta de El Yerro no es JSON válido.') from exc

        if not isinstance(payload, dict):
            raise AdapterError('La respuesta de El Yerro no es un objeto JSON.')

        catalogue = payload.get('catalogue')
        if not isinstance(catalogue, dict):
            raise AdapterError('Falta catalogue en la respuesta de El Yerro.')

        currency = (catalogue.get('currency') or '')
        if isinstance(currency, str):
            currency = currency.strip()
        else:
            currency = str(currency).strip() if currency else ''
        if not currency:
            raise AdapterError('Falta catalogue.currency en la respuesta de El Yerro.')

        products_block = payload.get('products')
        if not isinstance(products_block, dict):
            raise AdapterError('Falta products en la respuesta de El Yerro.')
        products = products_block.get('products')
        if not isinstance(products, list):
            raise AdapterError('products.products no es una lista.')

        categories_by_id = self._categories_by_id(products_block.get('categories'))

        offers = []
        for raw in products:
            offer = self._map_product(raw, business_slug, currency, categories_by_id)
            if offer:
                offers.append(offer)
        return offers

    @staticmethod
    def _categories_by_id(raw_categories):
        by_id = {}
        if not isinstance(raw_categories, list):
            return by_id
        for raw in raw_categories:
            if not isinstance(raw, dict):
                continue
            cat_id = raw.get('_id')
            if cat_id in (None, False, ''):
                continue
            cat_id = str(cat_id).strip()
            if not cat_id:
                continue
            name = raw.get('category') or raw.get('name') or ''
            if isinstance(name, str):
                name = name.strip()
            else:
                name = str(name).strip() if name else ''
            by_id[cat_id] = name
        return by_id

    def _map_product(self, raw, business_slug, currency, categories_by_id):
        if not isinstance(raw, dict):
            return None
        if raw.get('soldOut'):
            return None

        external_id = raw.get('_id')
        if external_id in (None, False, ''):
            return None
        external_id = str(external_id).strip()
        if not external_id:
            return None

        name = raw.get('name')
        if isinstance(name, str):
            name = name.strip()
        else:
            name = str(name).strip() if name else ''
        if not name:
            return None

        price = self._sale_price(raw)
        if price is None:
            return None

        slug = raw.get('slug')
        if isinstance(slug, str):
            slug = slug.strip()
        else:
            slug = str(slug).strip() if slug else ''
        product_url = False
        if slug:
            product_url = f'{_PUBLIC_BASE}/{business_slug}/product/{slug}'

        category_external_id = raw.get('category')
        if category_external_id in (None, False, ''):
            category_external_id = False
        else:
            category_external_id = str(category_external_id).strip() or False
        category_name = False
        if category_external_id:
            category_name = categories_by_id.get(category_external_id) or False

        return {
            'name': name,
            'price': price,
            'currency': currency,
            'external_id': external_id,
            'url': product_url,
            'category_external_id': category_external_id,
            'category_name': category_name,
        }

    @staticmethod
    def _sale_price(raw):
        """Prefer offer price when the product is marked in offer."""
        price = raw.get('price')
        offer_price = raw.get('offerPrice')
        in_offer = bool(raw.get('inOffer'))

        try:
            price = float(price)
        except (TypeError, ValueError):
            return None
        if price < 0:
            return None

        if in_offer:
            try:
                offer_price = float(offer_price)
            except (TypeError, ValueError):
                offer_price = None
            if offer_price is not None and offer_price > 0:
                return offer_price
        return price
