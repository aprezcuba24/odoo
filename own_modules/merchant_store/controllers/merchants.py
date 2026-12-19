# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.http import request

from odoo.addons.order_bridge.schemas.responses import SimpleErrorResponse
from odoo.addons.order_bridge.utils.decorators import (
    api_access,
    api_device_auth,
    api_json_response,
    api_validated_query,
)

from ..schemas import MessagingPriceQuery
from ..utils.decorators import api_merchant_store_enabled
from ..utils.serialization import (
    merchant_to_row,
    merchants_list_response,
    messaging_price_response,
    messaging_prices_list_response,
)


class MerchantStoreMerchantsController(http.Controller):
    @http.route(
        '/api/merchant_store/merchants',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    @api_access
    @api_merchant_store_enabled
    def merchants(self, catalog_company=None, **kwargs):
        company = catalog_company.sudo()
        merchants = request.env['merchant_store.merchant'].sudo().search([
            ('company_id', '=', company.id),
            ('active', '=', True),
        ], order='name, id')
        return api_json_response(merchants_list_response(merchants))

    @http.route(
        '/api/merchant_store/merchants/<int:merchant_id>',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    @api_access
    @api_merchant_store_enabled
    def merchant_detail(self, merchant_id, catalog_company=None, **kwargs):
        company = catalog_company.sudo()
        merchant = request.env['merchant_store.merchant'].sudo().browse(merchant_id).exists()
        if not merchant or not merchant.active or merchant.company_id != company:
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        return api_json_response(merchant_to_row(merchant))

    @http.route(
        '/api/merchant_store/messaging-prices',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    @api_device_auth
    @api_merchant_store_enabled
    @api_validated_query(MessagingPriceQuery)
    def messaging_prices(self, api_device=None, q=None, **kwargs):
        company = api_device.sudo().company_id
        neighborhood = (
            request.env['order_bridge.neighborhood']
            .sudo()
            .with_context(active_test=False)
            .browse(q.neighborhood_id)
            .exists()
        )
        if not neighborhood or neighborhood.company_id != company:
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        merchants = request.env['merchant_store.merchant'].sudo().search([
            ('company_id', '=', company.id),
            ('active', '=', True),
        ], order='name, id')
        prices = request.env['merchant_store.messaging_price'].sudo().search([
            ('merchant_id', 'in', merchants.ids),
            ('neighborhood_id', '=', neighborhood.id),
        ])
        by_merchant = {}
        negotiable_by_merchant = {}
        for row in prices:
            if row.negotiable:
                by_merchant[row.merchant_id.id] = 0.0
                negotiable_by_merchant[row.merchant_id.id] = True
            else:
                by_merchant[row.merchant_id.id] = float(row.price)
                negotiable_by_merchant[row.merchant_id.id] = False
        currency = company.currency_id.name if company.currency_id else None
        return api_json_response(
            messaging_prices_list_response(
                merchants,
                neighborhood,
                by_merchant,
                currency,
                negotiable_by_merchant_id=negotiable_by_merchant,
            )
        )

    @http.route(
        '/api/merchant_store/merchants/<int:merchant_id>/messaging-price',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    @api_device_auth
    @api_merchant_store_enabled
    @api_validated_query(MessagingPriceQuery)
    def merchant_messaging_price(self, merchant_id, api_device=None, q=None, **kwargs):
        company = api_device.sudo().company_id
        merchant = request.env['merchant_store.merchant'].sudo().browse(merchant_id).exists()
        if not merchant or not merchant.active or merchant.company_id != company:
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        neighborhood = (
            request.env['order_bridge.neighborhood']
            .sudo()
            .with_context(active_test=False)
            .browse(q.neighborhood_id)
            .exists()
        )
        if not neighborhood or neighborhood.company_id != company:
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        amount, negotiable = merchant.get_messaging_terms(neighborhood)
        return api_json_response(
            messaging_price_response(merchant, neighborhood, amount, negotiable=negotiable)
        )
