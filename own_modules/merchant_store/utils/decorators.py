# Part of Odoo. See LICENSE file for full copyright and licensing details.

import functools

from odoo.http import request

from odoo.addons.order_bridge.schemas.responses import (
    SimpleErrorResponse,
    UnauthorizedErrorResponse,
)
from odoo.addons.order_bridge.utils.decorators import (
    api_cors_preflight,
    api_json_response,
    get_bearer_device_key,
)

from .catalog import merchant_store_app_enabled
from .constants import MERCHANT_STORE_ADMIN_SCOPE


def api_merchant_store_enabled(endpoint):
    """Return 404 when company_onboarding has Comercios off for the request company.

    Prefer ``catalog_company`` (public catalog via ``api_access``); fall back to
    the device company for authenticated routes (checkout, orders, purchases)
    and to the admin API user company.
    """

    @functools.wraps(endpoint)
    def wrapper(self, *args, **kwargs):
        company = kwargs.get('catalog_company')
        if company is None:
            device = kwargs.get('api_device')
            company = device.sudo().company_id if device else None
        if company is None:
            admin_user = kwargs.get('admin_user')
            company = admin_user.company_id if admin_user else None
        if company is not None and not merchant_store_app_enabled(company):
            return api_json_response(SimpleErrorResponse(error='not_found'), 404)
        return endpoint(self, *args, **kwargs)

    return wrapper


def resolve_merchant_store_admin_user():
    """Return the merchant API user for a scoped admin Bearer key, or empty."""
    Users = request.env['res.users']
    key = get_bearer_device_key()
    if not key:
        return Users.browse()
    uid = request.env['res.users.apikeys']._check_credentials(
        scope=MERCHANT_STORE_ADMIN_SCOPE,
        key=key,
    )
    if not uid:
        return Users.browse()
    user = Users.sudo().browse(uid).exists()
    if not user or not user.active or not user.merchant_store_is_api_user:
        return Users.browse()
    return user


def api_merchant_store_admin_auth(endpoint):
    """Authenticate admin routes with a ``merchant_store_admin`` Bearer key."""

    @functools.wraps(endpoint)
    def wrapper(self, *args, **kwargs):
        if request.httprequest.method == 'OPTIONS':
            return api_cors_preflight()
        user = resolve_merchant_store_admin_user()
        if not user:
            return api_json_response(
                UnauthorizedErrorResponse(
                    error='unauthorized',
                    message='Clave de API no válida o ausente',
                ),
                401,
            )
        request.update_env(user=user.id)
        kwargs['admin_user'] = request.env.user
        return endpoint(self, *args, **kwargs)

    return wrapper
