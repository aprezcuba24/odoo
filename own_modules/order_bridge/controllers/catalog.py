# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.http import request

from ..schemas import ProductsListQuery
from ..schemas.responses import CheckoutCurrencyResponse, SimpleErrorResponse
from ..utils.client_version import client_uses_legacy_flat_variants
from ..utils.currency import checkout_currency_payload
from ..utils.decorators import api_access, api_device_auth, api_json_response, api_validated_query
from ..utils.order_stock import filter_available_products, get_catalog_warehouse
from ..utils.serialization import (
    categories_list_response,
    group_products_by_template,
    product_to_detail_response,
    products_page_response,
)


class CatalogController(http.Controller):
    @http.route('/api/order_bridge/categories', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False)
    @api_access
    def categories(self, product_domain=None, **kwargs):
        Product = request.env['product.product'].sudo()
        Category = request.env['product.category'].sudo()
        categ_ids = list({cid for cid in Product.search(product_domain).mapped('product_tmpl_id.categ_id').ids if cid})
        if not categ_ids:
            categories = Category.browse([])
        else:
            categories = Category.search([('id', 'in', categ_ids)], order='order_bridge_sequence, complete_name, id')
        return api_json_response(categories_list_response(categories))

    @http.route('/api/order_bridge/products', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False)
    @api_access
    @api_validated_query(ProductsListQuery)
    def products(self, product_domain=None, catalog_company=None, q=None, **kwargs):
        domain = list(product_domain)
        if q.category_id is not None:
            domain.append(('product_tmpl_id.categ_id', 'child_of', q.category_id))
        if q.search:
            domain.extend([
                '|',
                ('name', 'ilike', q.search),
                ('product_tmpl_id.attribute_line_ids.value_ids.name', 'ilike', q.search),
            ])
        Product = request.env['product.product'].sudo().with_company(catalog_company)
        all_products = Product.search(domain, order='name, id')
        stock_installed, warehouse, precision = get_catalog_warehouse(
            request.env, catalog_company
        )
        available = filter_available_products(
            all_products, stock_installed, warehouse, precision
        )
        # TODO(legacy-variants <= 1.0.15): eliminar rama al retirar clientes <= 1.0.15.
        if client_uses_legacy_flat_variants(
            request.httprequest.headers.get('X-App-Version')
        ):
            total = len(available)
            page = available[q.offset : q.offset + q.limit]
        else:
            groups = group_products_by_template(available)
            total = len(groups)
            page = groups[q.offset : q.offset + q.limit]
        return api_json_response(
            products_page_response(page, q.limit, q.offset, total),
        )

    @http.route('/api/order_bridge/products/<int:product_id>', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False)
    @api_access
    def product_detail(self, product_id, product_domain=None, catalog_company=None, **kwargs):
        Product = request.env['product.product'].sudo().with_company(catalog_company)
        # exists() ignores active; inactive rows still resolve so push links can fall back.
        prod = Product.with_context(active_test=False).browse(product_id).exists()
        if not prod:
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        archived_fallback = not prod.active
        if not archived_fallback and not prod.filtered_domain(product_domain):
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        stock_installed, warehouse, precision = get_catalog_warehouse(
            request.env, catalog_company
        )
        # TODO(legacy-variants <= 1.0.15): eliminar rama al retirar clientes <= 1.0.15.
        if client_uses_legacy_flat_variants(
            request.httprequest.headers.get('X-App-Version')
        ):
            if archived_fallback:
                return api_json_response(SimpleErrorResponse(error='not_found'), 404)
            available = filter_available_products(
                prod, stock_installed, warehouse, precision
            )
            if prod not in available:
                return api_json_response(SimpleErrorResponse(error='not_found'), 404)
            return api_json_response(product_to_detail_response(prod))
        siblings = Product.search(
            list(product_domain) + [('product_tmpl_id', '=', prod.product_tmpl_id.id)],
            order='id',
        )
        available = filter_available_products(
            siblings, stock_installed, warehouse, precision
        )
        if archived_fallback:
            if not available:
                return api_json_response(SimpleErrorResponse(error='not_found'), 404)
            groups = group_products_by_template(available)
            if not groups:
                return api_json_response(SimpleErrorResponse(error='not_found'), 404)
            representative, variant_list = groups[0]
            return api_json_response(
                product_to_detail_response(representative, variants=variant_list),
            )
        if prod not in available:
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        return api_json_response(product_to_detail_response(prod, variants=available))

    @http.route(
        '/api/order_bridge/checkout-currency',
        type='http',
        auth='public',
        methods=['GET', 'OPTIONS'],
        csrf=False,
    )
    @api_device_auth
    def checkout_currency(self, api_device=None, api_partner=None, **kwargs):
        device = api_device.sudo()
        partner = api_partner.sudo()
        company = request.env['res.company']._order_bridge_catalog_company_for_partner(
            partner, device.company_id,
        )
        payload = checkout_currency_payload(request.env, company)
        return api_json_response(CheckoutCurrencyResponse(**payload))
