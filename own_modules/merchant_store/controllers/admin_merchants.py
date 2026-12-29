# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http

from odoo.addons.order_bridge.utils.decorators import api_json_response

from ..schemas.admin import AdminMerchantRow, AdminMerchantsResponse
from ..utils.admin import assigned_merchant_store_merchants
from ..utils.decorators import api_merchant_store_admin_auth, api_merchant_store_enabled


class MerchantStoreAdminMerchantsController(http.Controller):
    @http.route(
        "/api/merchant_store/admin/merchants",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    def admin_merchants(self, admin_user=None, **kwargs):
        merchants = assigned_merchant_store_merchants(admin_user).sorted(
            lambda merchant: (merchant.name or "", merchant.id),
        )
        return api_json_response(
            AdminMerchantsResponse(
                items=[
                    AdminMerchantRow(
                        id=merchant.id,
                        name=merchant.name,
                        active=bool(merchant.active),
                    )
                    for merchant in merchants
                ],
                total=len(merchants),
            ),
        )
