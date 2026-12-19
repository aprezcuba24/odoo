# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.http import request

from ..utils.decorators import get_bearer_device_key

_PUBLIC_IMAGE_MODELS = frozenset({
    'product.product',
    'product.template',
    'order_bridge.banner',
    'merchant_store.merchant',
})


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _pre_dispatch(cls, rule, args):
        super()._pre_dispatch(rule, args)
        if not request.db:
            return
        cls._order_bridge_bind_public_image_company(args)
        apk_version = request.httprequest.headers.get('X-App-Version')
        if not apk_version:
            return
        request.env['order_bridge.device'].order_bridge_sync_apk_version(
            get_bearer_device_key(),
            apk_version,
        )

    @classmethod
    def _order_bridge_bind_public_image_company(cls, args):
        """Remember the record company for public catalog ``/web/image`` URLs.

        ``<img>`` requests send neither ``X-Company-Slug`` nor an Odoo session, so
        ``env.company`` stays on the main company. Catalog access checks compare
        that company with the product, banner or merchant. Store the record
        company here so ``ir.binary`` can evaluate ``_can_return_content`` with
        ``sudo().with_company(...)`` (the public user cannot switch companies).
        """
        path = request.httprequest.path or ''
        if not path.startswith('/web/image'):
            return
        user = request.env.user
        if not user or not user._is_public():
            return
        args = args or {}
        if args.get('xmlid'):
            return
        model = args.get('model')
        res_id = args.get('id')
        if model not in _PUBLIC_IMAGE_MODELS or not res_id or model not in request.env:
            return
        record = request.env[model].sudo().browse(int(res_id)).exists()
        if not record:
            return
        company = record.company_id
        if not company:
            return
        request.order_bridge_public_image = (model, int(res_id), company)
