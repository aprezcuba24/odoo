# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request

from odoo.addons.order_bridge.schemas.responses import SimpleErrorResponse
from odoo.addons.order_bridge.utils.constant import DEFAULT_STORE_STATE
from odoo.addons.order_bridge.utils.decorators import (
    api_json_response,
    api_validated_query,
)
from odoo.addons.order_bridge.utils.serialization import _product_image_urls

from ..schemas.admin import (
    AdminMerchantQuery,
    AdminOrderDetailResponse,
    AdminOrderLineOut,
    AdminOrdersListQuery,
    AdminOrdersPageResponse,
    AdminOrderSummary,
)
from ..utils.admin import (
    find_admin_order,
    resolve_merchant_store_admin_merchant,
)
from ..utils.decorators import api_merchant_store_admin_auth, api_merchant_store_enabled


def _not_found():
    return api_json_response(SimpleErrorResponse(error="not_found"), 404)


def _many2one_id(record):
    return record.id if record else None


def _order_summary(order):
    return AdminOrderSummary(
        id=order.id,
        name=order.name,
        merchant_id=order.merchant_id.id,
        merchant_name=order.merchant_id.name,
        client_checkout_id=order.client_checkout_id,
        order_bridge_order_id=_many2one_id(order.order_bridge_order_id),
        state=order.state,
        store_state=order.order_bridge_store_state or DEFAULT_STORE_STATE,
        date_order=order.date_order.isoformat() if order.date_order else None,
        amount_untaxed=float(order.amount_untaxed or 0.0),
        amount_tax=float(order.amount_tax or 0.0),
        amount_total=float(order.amount_total or 0.0),
        messaging_fee=float(order.messaging_fee or 0.0),
        messaging_fee_negotiable=bool(order.messaging_fee_negotiable),
        amount_total_with_messaging=float(order.amount_total_with_messaging or 0.0),
        currency=order.currency_id.name if order.currency_id else None,
        digital_payment=bool(order.order_bridge_digital_payment),
    )


def _line_image_urls(line):
    product = line.with_context(active_test=False).product_id
    if not product:
        return None, None
    try:
        return _product_image_urls(product)
    except AccessError:
        return None, None


def _order_line_response(line):
    product = line.with_context(active_test=False).product_id
    image_url, thumb_url = _line_image_urls(line)
    return AdminOrderLineOut(
        product_id=product.id,
        name=line.name,
        qty=float(line.product_uom_qty),
        price_unit=float(line.price_unit),
        price_subtotal=float(line.price_subtotal),
        image_url=image_url,
        image_thumbnail_url=thumb_url,
    )


def _order_detail(order):
    lines = order.order_line.with_context(active_test=False).filtered(
        lambda line: not line.display_type and line.product_id,
    )
    summary = _order_summary(order)
    return AdminOrderDetailResponse.model_validate(
        {
            **summary.model_dump(),
            "lines": [_order_line_response(line) for line in lines],
        },
    )


class MerchantStoreAdminOrdersController(http.Controller):
    @http.route(
        "/api/merchant_store/admin/orders",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminOrdersListQuery)
    def admin_orders(self, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        domain = [("merchant_id", "=", merchant.id)]
        if q.store_state:
            domain.append(("order_bridge_store_state", "=", q.store_state))
        Order = request.env["sale.order"].with_company(admin_user.company_id)
        total = Order.search_count(domain)
        orders = Order.search(
            domain,
            order="date_order desc, id desc",
            limit=q.limit,
            offset=q.offset,
        )
        return api_json_response(
            AdminOrdersPageResponse(
                items=[_order_summary(order) for order in orders],
                limit=q.limit,
                offset=q.offset,
                total=total,
                merchant_id=merchant.id,
            ),
        )

    @http.route(
        "/api/merchant_store/admin/orders/<int:order_id>",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminMerchantQuery)
    def admin_order_detail(self, order_id, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        order = find_admin_order(
            request.env,
            merchant,
            order_id,
        )
        if not order:
            return _not_found()
        return api_json_response(_order_detail(order))
