# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.http import request

from ..schemas import OrderCreateBody, OrdersListQuery
from ..schemas.responses import MessageErrorResponse, SimpleErrorResponse
from ..utils.concurrency import pg_advisory_xact_lock_device
from ..utils.currency import resolve_order_currency_and_pricelist
from ..utils.decorators import (
    api_cors_preflight,
    api_device_auth,
    api_idempotent,
    api_json_response,
    api_validated_json_body,
    api_validated_query,
    catalog_context_for_partner,
    order_create_body_validation_context,
)
from ..utils.order_stock import get_order_bridge_warehouse
from ..utils.serialization import (
    order_cancel_response,
    orders_page_response,
    sale_order_to_created_response,
    sale_order_to_detail_response,
)


def _orders_create_idempotent_lookup(api_device, body, **_kwargs):
    return request.env['sale.order'].sudo().order_bridge_find_idempotent(
        api_device.sudo(), body,
    )


class OrdersController(http.Controller):
    @http.route('/api/order_bridge/orders', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False)
    @api_device_auth
    @api_validated_query(OrdersListQuery)
    def orders(self, api_device=None, api_partner=None, q=None, **kwargs):
        partner = api_partner.sudo()
        limit = q.limit
        offset = q.offset
        state = q.state
        domain = [
            ('partner_id', '=', partner.id),
            ('order_bridge_origin', 'in', ['app', 'admin']),
        ]
        if state:
            domain.append(('state', '=', state))
        Order = request.env['sale.order'].sudo()
        orders = Order.search(domain, limit=limit, offset=offset, order='date_order desc, id desc')
        total = Order.search_count(domain)
        return api_json_response(orders_page_response(orders, limit, offset, total))

    @http.route('/api/order_bridge/orders', type='http', auth='public', methods=['POST'], csrf=False)
    @api_device_auth
    @api_validated_json_body(OrderCreateBody, validation_context=order_create_body_validation_context)
    @api_idempotent(
        lookup=_orders_create_idempotent_lookup,
        to_response=sale_order_to_created_response,
    )
    def orders_create(self, api_device=None, api_partner=None, body=None, **kwargs):
        partner = api_partner.sudo()
        device = api_device.sudo()
        pg_advisory_xact_lock_device(request.env.cr, device.id)
        _catalog_company, product_domain = catalog_context_for_partner(
            partner, device.company_id,
        )
        # Public auth has no tenant in env.companies; with_company so sale's
        # _check_order_line_company_id (_accessible_branches) accepts same-company products.
        Order = request.env['sale.order'].sudo().with_company(_catalog_company)
        line_cmds, products, line_error = self._build_line_commands(body.lines, product_domain)
        if line_error:
            return line_error
        try:
            _target_currency, pricelist = resolve_order_currency_and_pricelist(
                request.env,
                _catalog_company,
                partner,
                products,
                payment_method=body.payment_method,
            )
        except UserError as e:
            return api_json_response(
                MessageErrorResponse(error='validation', message=str(e)),
                400,
            )
        open_order = Order.order_bridge_find_open_reviewing(
            device,
            partner,
            _catalog_company,
            pricelist,
            body.payment_method,
            client_purchase_id=body.client_purchase_id,
        )
        try:
            with request.env.cr.savepoint():
                if open_order:
                    order = open_order.order_bridge_append_lines(
                        body.lines,
                        device=device,
                        client_key=body.client_order_id,
                        promo_code=body.promo_code,
                        digital_payment=bool(body.digital_payment),
                        client_purchase_id=body.client_purchase_id,
                    )
                else:
                    order_vals = {
                        'partner_id': partner.id,
                        'company_id': _catalog_company.id,
                        'pricelist_id': pricelist.id,
                        'order_bridge_origin': 'app',
                        'order_bridge_device_id': device.id,
                        'order_bridge_payment_mode': body.payment_method,
                        'order_bridge_digital_payment': bool(body.digital_payment),
                        'order_line': line_cmds,
                    }
                    if body.client_order_id:
                        order_vals['order_bridge_client_order_id'] = body.client_order_id
                    if body.client_purchase_id:
                        order_vals['order_bridge_purchase_id'] = body.client_purchase_id
                    warehouse = get_order_bridge_warehouse(request.env, _catalog_company)
                    if warehouse:
                        order_vals['warehouse_id'] = warehouse.id
                    create_env = Order
                    if body.promo_code:
                        create_env = Order.with_context(order_bridge_promo_code=body.promo_code)
                    order = create_env.create(order_vals)
        except UserError as e:
            return api_json_response(
                MessageErrorResponse(error='validation', message=str(e)),
                400,
            )
        return api_json_response(sale_order_to_created_response(order))

    def _build_line_commands(self, lines, product_domain):
        line_cmds = []
        products = []
        Product = request.env['product.product'].sudo()
        for line in lines:
            product = Product.browse(line.product_id).exists()
            if not product or not product.filtered_domain(product_domain):
                return None, None, api_json_response(
                    MessageErrorResponse(
                        error='validation',
                        message=f'el producto {line.product_id} no está disponible',
                    ),
                    400,
                )
            products.append(product)
            line_cmds.append(Command.create({
                'product_id': product.id,
                'product_uom_qty': line.qty,
            }))
        return line_cmds, products, None

    def _retrieve_order(self, order_id, api_partner):
        order = request.env['sale.order'].sudo().browse(order_id).exists()
        if not order or order.partner_id.id != api_partner.id or order.order_bridge_origin not in ('app', 'admin'):
            return None, api_json_response(SimpleErrorResponse(error='not_found'), 404)
        return order, None

    @http.route('/api/order_bridge/orders/<int:order_id>', type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False)
    @api_device_auth
    def order_detail(self, order_id, api_partner=None, **kwargs):
        order, error = self._retrieve_order(order_id, api_partner)
        if error:
            return error
        return api_json_response(sale_order_to_detail_response(order))

    @http.route(
        '/api/order_bridge/orders/<int:order_id>/cancel',
        type='http',
        auth='public',
        methods=['POST', 'OPTIONS'],
        csrf=False,
    )
    @api_device_auth
    def order_cancel(self, order_id, api_device=None, api_partner=None, **kwargs):
        if request.httprequest.method == 'OPTIONS':
            return api_cors_preflight()
        order, error = self._retrieve_order(order_id, api_partner)
        if error:
            return error
        if order.state != 'draft':
            return api_json_response(
                MessageErrorResponse(
                    error='forbidden',
                    message='no se puede cancelar este pedido en su estado actual',
                ),
                400,
            )
        try:
            order.action_cancel()
        except UserError as e:
            return api_json_response(
                MessageErrorResponse(error='validation', message=str(e)),
                400,
            )
        return api_json_response(order_cancel_response(order))
