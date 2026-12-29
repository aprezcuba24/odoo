# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tools.misc import limited_field_access_token

from odoo.addons.order_bridge.schemas.responses import (
    MessageErrorResponse,
    SimpleErrorResponse,
)
from odoo.addons.order_bridge.utils.decorators import api_json_response
from odoo.addons.order_bridge.utils.serialization import (
    _product_image_urls,
    _product_template_image_urls,
)


def parse_admin_merchant_id(raw):
    """Return a positive merchant id, None if omitted, or False if invalid."""
    if raw is None or raw is False or not raw:
        return None
    try:
        merchant_id = int(raw)
    except (TypeError, ValueError):
        return False
    if merchant_id <= 0:
        return False
    return merchant_id


def assigned_merchant_store_merchants(user):
    """Merchants of ``user``'s company assigned to the API account, including inactive."""
    return user.merchant_store_merchant_ids.filtered(
        lambda merchant: merchant.company_id == user.company_id,
    )


def resolve_merchant_store_admin_merchant(user, merchant_id=None):
    """Resolve the merchant for an admin API request.

    Returns ``(merchant, error_response)``. ``error_response`` is an HTTP
    response when the request cannot proceed.
    """
    assigned = assigned_merchant_store_merchants(user)
    parsed = parse_admin_merchant_id(merchant_id)
    if parsed is False:
        return assigned.browse(), api_json_response(
            MessageErrorResponse(
                error="validation",
                message="merchant_id no es válido",
            ),
            400,
        )
    if not assigned:
        return assigned, api_json_response(
            SimpleErrorResponse(error="not_found"),
            404,
        )
    if parsed is None:
        if len(assigned) == 1:
            return assigned, None
        return assigned.browse(), api_json_response(
            MessageErrorResponse(
                error="validation",
                message="merchant_id es obligatorio cuando la cuenta tiene varios comercios",
            ),
            400,
        )
    merchant = assigned.filtered(lambda rec: rec.id == parsed)
    if not merchant:
        return assigned.browse(), api_json_response(
            SimpleErrorResponse(error="not_found"),
            404,
        )
    return merchant, None


def admin_product_templates(env):
    return env["product.template"].with_context(active_test=False)


def find_admin_product(env, merchant, product_id):
    return admin_product_templates(env).search(
        [
            ("id", "=", product_id),
            ("merchant_id", "=", merchant.id),
        ],
        limit=1,
    )


def find_admin_order(env, merchant, order_id):
    return env["sale.order"].search(
        [
            ("id", "=", order_id),
            ("merchant_id", "=", merchant.id),
        ],
        limit=1,
    )


def _admin_image_company(record):
    if record._name == "product.product":
        return record.sudo().product_tmpl_id.company_id
    return record.sudo().company_id


def _admin_sign_image_url(url, record, field_name):
    """Append a binary access token when the image is not publicly readable."""
    if not url:
        return url
    rec = record.sudo()
    company = _admin_image_company(rec)
    checker = rec.with_company(company) if company else rec
    if checker._can_return_content(field_name):
        return url
    token = limited_field_access_token(rec, field_name, scope="binary")
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}access_token={token}"


def admin_product_template_image_urls(tmpl):
    image_url, thumb_url = _product_template_image_urls(tmpl)
    return (
        _admin_sign_image_url(image_url, tmpl, "image_512"),
        _admin_sign_image_url(thumb_url, tmpl, "image_128"),
    )


def admin_product_variant_image_urls(variant):
    image_url, thumb_url = _product_image_urls(variant)
    return (
        _admin_sign_image_url(image_url, variant, "image_512"),
        _admin_sign_image_url(thumb_url, variant, "image_128"),
    )
