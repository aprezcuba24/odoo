# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.http import request

from odoo.addons.order_bridge.schemas.responses import (
    SimpleErrorResponse,
    UnauthorizedErrorResponse,
)
from odoo.addons.order_bridge.utils.decorators import (
    api_json_response,
    api_validated_json_body,
)

from ..schemas.admin import AdminLoginBody, AdminLoginResponse
from ..utils.catalog import merchant_store_app_enabled


class MerchantStoreAdminAuthController(http.Controller):
    @http.route(
        '/api/merchant_store/admin/login',
        type='http',
        auth='public',
        methods=['POST', 'OPTIONS'],
        csrf=False,
        save_session=False,
    )
    @api_validated_json_body(AdminLoginBody)
    def admin_login(self, body=None, **kwargs):
        user = request.env['res.users'].merchant_store_authenticate_admin(
            body.login,
            body.password,
        )
        if not user:
            return api_json_response(
                UnauthorizedErrorResponse(
                    error='unauthorized',
                    message='Usuario o contraseña no válidos',
                ),
                401,
            )
        if not merchant_store_app_enabled(user.company_id):
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        access_token, expires_at = user.merchant_store_issue_admin_key()
        return api_json_response(AdminLoginResponse(
            access_token=access_token,
            expires_at=expires_at,
        ))
