# Part of Odoo. See LICENSE file for full copyright and licensing details.

from psycopg2 import IntegrityError

from odoo import Command, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

from odoo.addons.order_bridge.schemas.responses import (
    MessageErrorResponse,
    SimpleErrorResponse,
)
from odoo.addons.order_bridge.utils.decorators import (
    api_json_response,
    api_validated_json_body,
    api_validated_query,
)
from odoo.addons.order_bridge.utils.serialization import _product_template_image_urls

from ..schemas.admin import (
    AdminCurrenciesResponse,
    AdminCurrencyRow,
    AdminMerchantQuery,
    AdminProductCreateBody,
    AdminProductDeletedResponse,
    AdminProductPatchBody,
    AdminProductResponse,
    AdminProductsListQuery,
    AdminProductsPageResponse,
    AdminTaxesResponse,
    AdminTaxRow,
    AdminUomRow,
    AdminUomsResponse,
)
from ..utils.admin import (
    admin_product_templates,
    find_admin_product,
    resolve_merchant_store_admin_merchant,
)
from ..utils.decorators import api_merchant_store_admin_auth, api_merchant_store_enabled
from .admin_variants import product_detail_response


def _not_found():
    return api_json_response(SimpleErrorResponse(error="not_found"), 404)


def _validation(message):
    return api_json_response(
        MessageErrorResponse(error="validation", message=message),
        400,
    )


def _admin_products():
    return admin_product_templates(request.env)


def _find_admin_product(merchant, product_id):
    return find_admin_product(request.env, merchant, product_id)


def _tax_rows(taxes):
    return [
        AdminTaxRow(id=tax.id, name=tax.name, amount=float(tax.amount)) for tax in taxes
    ]


def _product_response(product):
    image_url, thumb_url = _product_template_image_urls(product)
    currency = product.price_currency_id or product.currency_id
    return AdminProductResponse(
        id=product.id,
        name=product.name,
        merchant_id=product.merchant_id.id,
        active=bool(product.active),
        description_sale=product.description_sale,
        uom_id=product.uom_id.id if product.uom_id else None,
        uom_name=product.uom_id.name if product.uom_id else None,
        taxes=_tax_rows(product.taxes_id),
        image_url=image_url,
        image_thumbnail_url=thumb_url,
        list_price=float(product.list_price or 0.0),
        price_currency_id=product.price_currency_id.id
        if product.price_currency_id
        else None,
        currency=currency.name if currency else None,
    )


def _sale_taxes(company, tax_ids):
    taxes = request.env["account.tax"].search(
        [
            ("id", "in", tax_ids),
            ("type_tax_use", "=", "sale"),
            ("company_id", "=", company.id),
        ]
    )
    if set(taxes.ids) != set(tax_ids):
        return None
    return taxes


def _uom_or_error(uom_id):
    uom = request.env["uom.uom"].browse(uom_id).exists()
    if not uom:
        return None, _validation("uom_id no es válido")
    return uom, None


def _currency_or_error(currency_id):
    currency = (
        request.env["res.currency"]
        .with_context(active_test=False)
        .browse(currency_id)
        .exists()
    )
    if not currency or not currency.active:
        return None, _validation("price_currency_id no es válido")
    return currency, None


class MerchantStoreAdminProductsController(http.Controller):
    @http.route(
        "/api/merchant_store/admin/products",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminProductsListQuery)
    def admin_products(self, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        domain = [("merchant_id", "=", merchant.id)]
        if q.search:
            domain.append(("name", "ilike", q.search))
        Product = _admin_products().with_company(admin_user.company_id)
        total = Product.search_count(domain)
        products = Product.search(
            domain,
            order="name, id",
            limit=q.limit,
            offset=q.offset,
        )
        return api_json_response(
            AdminProductsPageResponse(
                items=[_product_response(product) for product in products],
                limit=q.limit,
                offset=q.offset,
                total=total,
                merchant_id=merchant.id,
            )
        )

    @http.route(
        "/api/merchant_store/admin/products",
        type="http",
        auth="public",
        methods=["POST", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminProductCreateBody)
    def admin_products_create(self, admin_user=None, body=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            body.merchant_id,
        )
        if error:
            return error
        vals = {
            "name": body.name,
            "merchant_id": merchant.id,
            "sale_ok": True,
            "purchase_ok": False,
            "active": body.active,
        }
        if body.description_sale is not None:
            vals["description_sale"] = body.description_sale
        if body.uom_id is not None:
            _uom, uom_error = _uom_or_error(body.uom_id)
            if uom_error:
                return uom_error
            vals["uom_id"] = body.uom_id
        if body.taxes_id is not None:
            taxes = _sale_taxes(admin_user.company_id, body.taxes_id)
            if taxes is None:
                return _validation("taxes_id contiene impuestos no válidos")
            vals["taxes_id"] = [Command.set(taxes.ids)]
        if body.image_1920:
            vals["image_1920"] = body.image_1920
        if body.list_price is not None:
            vals["list_price"] = body.list_price
        if body.price_currency_id is not None:
            _currency, currency_error = _currency_or_error(body.price_currency_id)
            if currency_error:
                return currency_error
            vals["price_currency_id"] = body.price_currency_id
        try:
            product = _admin_products().with_company(admin_user.company_id).create(vals)
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        return api_json_response(_product_response(product), 201)

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminMerchantQuery)
    def admin_product_detail(self, product_id, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        product = _find_admin_product(merchant, product_id)
        if not product:
            return _not_found()
        return api_json_response(product_detail_response(product))

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>",
        type="http",
        auth="public",
        methods=["PATCH", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminProductPatchBody)
    def admin_product_patch(self, product_id, admin_user=None, body=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            request.params.get("merchant_id"),
        )
        if error:
            return error
        product = _find_admin_product(merchant, product_id)
        if not product:
            return _not_found()
        vals = {}
        data = body.model_dump(exclude_unset=True)
        if "name" in data and data["name"]:
            vals["name"] = data["name"]
        if "description_sale" in data:
            vals["description_sale"] = data["description_sale"] or False
        if "active" in data and data["active"] is not None:
            vals["active"] = data["active"]
        if "uom_id" in data and data["uom_id"] is not None:
            _uom, uom_error = _uom_or_error(data["uom_id"])
            if uom_error:
                return uom_error
            vals["uom_id"] = data["uom_id"]
        if "taxes_id" in data and data["taxes_id"] is not None:
            taxes = _sale_taxes(admin_user.company_id, data["taxes_id"])
            if taxes is None:
                return _validation("taxes_id contiene impuestos no válidos")
            vals["taxes_id"] = [Command.set(taxes.ids)]
        if "image_1920" in data:
            vals["image_1920"] = data["image_1920"] or False
        if "list_price" in data and data["list_price"] is not None:
            vals["list_price"] = data["list_price"]
        if "price_currency_id" in data and data["price_currency_id"] is not None:
            _currency, currency_error = _currency_or_error(data["price_currency_id"])
            if currency_error:
                return currency_error
            vals["price_currency_id"] = data["price_currency_id"]
        if "merchant_id" in data and data["merchant_id"] is not None:
            new_merchant, merchant_error = resolve_merchant_store_admin_merchant(
                admin_user,
                data["merchant_id"],
            )
            if merchant_error:
                return merchant_error
            vals["merchant_id"] = new_merchant.id
        try:
            if vals:
                product.write(vals)
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        product.invalidate_recordset()
        return api_json_response(_product_response(product))

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>",
        type="http",
        auth="public",
        methods=["DELETE", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminMerchantQuery)
    def admin_product_delete(self, product_id, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        product = _find_admin_product(merchant, product_id)
        if not product:
            return _not_found()
        variant_ids = product.with_context(active_test=False).product_variant_ids.ids
        # sudo: the API group has no sale.order.line ACL until point 7.
        if (
            request.env["sale.order.line"]
            .sudo()
            .search_count(
                [
                    ("product_id", "in", variant_ids),
                ]
            )
        ):
            return _validation(
                "No se puede eliminar el producto porque ya se usó en pedidos. Desactívelo.",
            )
        try:
            with request.env.cr.savepoint():
                product.unlink()
        except (AccessError, UserError, ValidationError, IntegrityError):
            return _validation(
                "No se puede eliminar el producto porque ya se usó en pedidos. Desactívelo.",
            )
        return api_json_response(AdminProductDeletedResponse(id=product_id))

    @http.route(
        "/api/merchant_store/admin/uoms",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    def admin_uoms(self, admin_user=None, **kwargs):
        uoms = request.env["uom.uom"].search([], order="name, id")
        return api_json_response(
            AdminUomsResponse(
                items=[AdminUomRow(id=uom.id, name=uom.name) for uom in uoms],
                total=len(uoms),
            )
        )

    @http.route(
        "/api/merchant_store/admin/currencies",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    def admin_currencies(self, admin_user=None, **kwargs):
        currencies = request.env["res.currency"].search([], order="name, id")
        return api_json_response(
            AdminCurrenciesResponse(
                items=[
                    AdminCurrencyRow(
                        id=currency.id,
                        name=currency.name,
                        symbol=currency.symbol,
                    )
                    for currency in currencies
                ],
                total=len(currencies),
            )
        )

    @http.route(
        "/api/merchant_store/admin/taxes",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    def admin_taxes(self, admin_user=None, **kwargs):
        taxes = request.env["account.tax"].search(
            [
                ("type_tax_use", "=", "sale"),
                ("company_id", "=", admin_user.company_id.id),
            ],
            order="name, id",
        )
        return api_json_response(
            AdminTaxesResponse(
                items=_tax_rows(taxes),
                total=len(taxes),
            )
        )
