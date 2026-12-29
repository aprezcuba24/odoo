# Part of Odoo. See LICENSE file for full copyright and licensing details.

import importlib.util
import json
from pathlib import Path

from odoo.tests.common import HttpCase, TransactionCase, tagged

_MODULE_ROOT = Path(__file__).resolve().parents[1]


def _load_export_openapi():
    """Load ``scripts/export_openapi.py`` without treating ``scripts`` as a package."""
    path = _MODULE_ROOT / 'scripts' / 'export_openapi.py'
    spec = importlib.util.spec_from_file_location('merchant_store_export_openapi', path)
    if spec is None or spec.loader is None:
        raise RuntimeError('Cannot load export_openapi')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _assert_committed_spec(test, generated, docs_name, static_name):
    committed_path = _MODULE_ROOT / 'docs' / docs_name
    committed = json.loads(committed_path.read_text(encoding='utf-8'))
    test.assertEqual(
        generated,
        committed,
        f'Run: python3 own_modules/merchant_store/scripts/export_openapi.py ({docs_name})',
    )
    static_path = _MODULE_ROOT / 'static' / static_name
    test.assertTrue(static_path.is_file(), f'Run export_openapi.py to create static/{static_name}')
    test.assertEqual(
        committed_path.read_text(encoding='utf-8'),
        static_path.read_text(encoding='utf-8'),
        f'docs/{docs_name} and static/{static_name} must stay in sync',
    )


@tagged('post_install', '-at_install')
class TestMerchantStoreOpenapi(TransactionCase):
    def test_openapi_json_matches_generator(self):
        """Committed ``docs/openapi.json`` must match running ``export_openapi``."""
        mod = _load_export_openapi()
        generated = mod.build_spec(mod.load_merchant_store_schemas())
        _assert_committed_spec(self, generated, 'openapi.json', 'openapi.json')
        self.assertFalse(
            [path for path in generated['paths'] if '/admin/' in path],
            'Client OpenAPI must not include admin routes',
        )

    def test_admin_openapi_json_matches_generator(self):
        """Committed admin OpenAPI must match ``build_admin_spec``."""
        mod = _load_export_openapi()
        generated = mod.build_admin_spec(mod.load_merchant_store_schemas())
        _assert_committed_spec(self, generated, 'openapi-admin.json', 'openapi-admin.json')
        self.assertIn('adminBearer', generated['components']['securitySchemes'])
        self.assertIn('/api/merchant_store/admin/login', generated['paths'])
        self.assertIn('/api/merchant_store/admin/products', generated['paths'])
        self.assertIn('/api/merchant_store/admin/merchants', generated['paths'])
        self.assertIn('/api/merchant_store/admin/orders', generated['paths'])
        self.assertIn('/api/merchant_store/admin/dashboard', generated['paths'])
        self.assertIn(
            '/api/merchant_store/admin/dashboard/orders-timeseries',
            generated['paths'],
        )
        self.assertTrue(
            all(path.startswith('/api/merchant_store/admin/') for path in generated['paths']),
        )


@tagged('post_install', '-at_install')
class TestMerchantStoreOpenapiHttp(HttpCase):
    def test_admin_openapi_json_is_published(self):
        res = self.url_open('/api/merchant_store/admin/openapi.json', timeout=60)
        self.assertEqual(res.status_code, 200, res.text)
        payload = res.json()
        self.assertEqual(payload['openapi'], '3.1.0')
        self.assertIn('/api/merchant_store/admin/login', payload['paths'])
        self.assertIn('adminBearer', payload['components']['securitySchemes'])

        static = self.url_open('/merchant_store/static/openapi-admin.json', timeout=60)
        self.assertEqual(static.status_code, 200, static.text)
        self.assertEqual(static.json()['paths'], payload['paths'])

        client = self.url_open('/api/merchant_store/openapi.json', timeout=60)
        self.assertEqual(client.status_code, 200, client.text)
        self.assertFalse(
            [path for path in client.json()['paths'] if '/admin/' in path],
            'Client OpenAPI endpoint must not include admin routes',
        )
