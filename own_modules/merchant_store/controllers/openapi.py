# Part of Odoo. See LICENSE file for full copyright and licensing details.

from pathlib import Path

from odoo import http
from odoo.http import request

from odoo.addons.order_bridge.utils.decorators import CORS_HEADERS, api_cors_preflight

_ROOT = Path(__file__).resolve().parent.parent
_OPENAPI_FILE = next(
    (p for p in (_ROOT / 'static' / 'openapi.json', _ROOT / 'docs' / 'openapi.json') if p.is_file()),
    _ROOT / 'static' / 'openapi.json',
)
_ADMIN_OPENAPI_FILE = next(
    (
        p
        for p in (
            _ROOT / 'static' / 'openapi-admin.json',
            _ROOT / 'docs' / 'openapi-admin.json',
        )
        if p.is_file()
    ),
    _ROOT / 'static' / 'openapi-admin.json',
)


def _serve_openapi_file(path):
    if request.httprequest.method == 'OPTIONS':
        return api_cors_preflight()
    if not path.is_file():
        return request.not_found()
    body = path.read_bytes()
    return request.make_response(
        body,
        headers=[
            ('Content-Type', 'application/json; charset=utf-8'),
            ('Cache-Control', 'public, max-age=3600'),
            *CORS_HEADERS,
        ],
    )


class MerchantStoreOpenapiController(http.Controller):
    @http.route(
        '/api/merchant_store/openapi.json',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    def openapi_json(self, **_kwargs):
        return _serve_openapi_file(_OPENAPI_FILE)

    @http.route(
        '/api/merchant_store/admin/openapi.json',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    def admin_openapi_json(self, **_kwargs):
        return _serve_openapi_file(_ADMIN_OPENAPI_FILE)
