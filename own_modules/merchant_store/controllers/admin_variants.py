# Part of Odoo. See LICENSE file for full copyright and licensing details.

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
from odoo.addons.order_bridge.utils.serialization import (
    _product_image_urls,
    _product_template_image_urls,
)

from ..schemas.admin import (
    AdminAttributeCreateBody,
    AdminAttributeRow,
    AdminAttributesResponse,
    AdminAttributeValueCreateBody,
    AdminAttributeValueRow,
    AdminMerchantQuery,
    AdminProductAttributeLineOut,
    AdminProductAttributesBody,
    AdminProductAttributeValuesPatchBody,
    AdminProductDetailResponse,
    AdminProductTemplateAttributeValueRow,
    AdminTaxRow,
    AdminVariantAttributeValueRow,
    AdminVariantPatchBody,
    AdminVariantResponse,
    AdminVariantsResponse,
)
from ..utils.admin import (
    find_admin_product,
    resolve_merchant_store_admin_merchant,
)
from ..utils.decorators import api_merchant_store_admin_auth, api_merchant_store_enabled


def _not_found():
    return api_json_response(SimpleErrorResponse(error="not_found"), 404)


def _validation(message):
    return api_json_response(
        MessageErrorResponse(error="validation", message=message),
        400,
    )


def _tax_rows(taxes):
    return [
        AdminTaxRow(id=tax.id, name=tax.name, amount=float(tax.amount)) for tax in taxes
    ]


def _attribute_value_row(value):
    return AdminAttributeValueRow(
        id=value.id,
        name=value.name,
        html_color=value.html_color,
    )


def _attribute_row(attribute):
    values = attribute.value_ids.sorted(lambda rec: (rec.sequence, rec.id))
    return AdminAttributeRow(
        id=attribute.id,
        name=attribute.name,
        display_type=attribute.display_type,
        values=[_attribute_value_row(value) for value in values],
    )


def _always_attributes():
    return request.env["product.attribute"].search(
        [("create_variant", "=", "always")],
        order="sequence, id",
    )


def _find_always_attribute(attribute_id):
    return request.env["product.attribute"].search(
        [
            ("id", "=", attribute_id),
            ("create_variant", "=", "always"),
        ],
        limit=1,
    )


def _product_variants(product):
    return product.with_context(active_test=False).product_variant_ids.sorted("id")


def _variant_response(variant):
    image_url, thumb_url = _product_image_urls(variant)
    currency = variant.currency_id
    attribute_values = []
    ptavs = variant.product_template_attribute_value_ids.sorted(
        lambda rec: (rec.attribute_line_id.sequence, rec.id),
    )
    for ptav in ptavs:
        if ptav.attribute_id.create_variant != "always":
            continue
        attribute_values.append(
            AdminVariantAttributeValueRow(
                attribute_id=ptav.attribute_id.id,
                attribute_name=ptav.attribute_id.name,
                value_id=ptav.product_attribute_value_id.id,
                value_name=ptav.name,
            )
        )
    return AdminVariantResponse(
        id=variant.id,
        product_tmpl_id=variant.product_tmpl_id.id,
        name=variant.display_name,
        active=bool(variant.active),
        attribute_values=attribute_values,
        lst_price=float(variant.lst_price or 0.0),
        price_extra=float(variant.price_extra or 0.0),
        currency=currency.name if currency else None,
        image_url=image_url,
        image_thumbnail_url=thumb_url,
    )


def _ptav_row(ptav):
    value = ptav.product_attribute_value_id
    return AdminProductTemplateAttributeValueRow(
        id=ptav.id,
        value_id=value.id,
        name=ptav.name or value.name,
        html_color=ptav.html_color or value.html_color,
        price_extra=float(ptav.price_extra or 0.0),
    )


def _attribute_line_out(line):
    values = line.value_ids.sorted(lambda rec: (rec.sequence, rec.id))
    ptavs = line.product_template_value_ids.filtered(
        lambda rec: rec.ptav_active and rec.product_attribute_value_id in values,
    ).sorted(lambda rec: (rec.product_attribute_value_id.sequence, rec.id))
    return AdminProductAttributeLineOut(
        id=line.id,
        attribute_id=line.attribute_id.id,
        attribute_name=line.attribute_id.name,
        value_ids=values.ids,
        values=[_ptav_row(ptav) for ptav in ptavs],
    )


def product_detail_response(product):
    image_url, thumb_url = _product_template_image_urls(product)
    currency = product.price_currency_id or product.currency_id
    lines = product.attribute_line_ids.sorted(lambda rec: (rec.sequence, rec.id))
    return AdminProductDetailResponse(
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
        attribute_lines=[_attribute_line_out(line) for line in lines],
        variants=[_variant_response(variant) for variant in _product_variants(product)],
    )


def _resolved_merchant(admin_user, merchant_id):
    return resolve_merchant_store_admin_merchant(admin_user, merchant_id)


def _validated_attribute_lines(lines):
    commands = [Command.clear()]
    Attribute = request.env["product.attribute"]
    Value = request.env["product.attribute.value"]
    for line in lines:
        attribute = Attribute.browse(line.attribute_id).exists()
        if not attribute:
            return None, _validation("attribute_id no es válido")
        if attribute.create_variant != "always":
            return None, _validation(
                "Solo se admiten atributos que crean variantes al instante",
            )
        values = Value.search(
            [
                ("id", "in", line.value_ids),
                ("attribute_id", "=", attribute.id),
            ]
        )
        if set(values.ids) != set(line.value_ids):
            return None, _validation(
                "value_ids contiene valores que no pertenecen al atributo",
            )
        commands.append(
            Command.create(
                {
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(values.ids)],
                }
            )
        )
    return commands, None


class MerchantStoreAdminVariantsController(http.Controller):
    @http.route(
        "/api/merchant_store/admin/attributes",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminMerchantQuery)
    def admin_attributes(self, admin_user=None, q=None, **kwargs):
        _merchant, error = _resolved_merchant(admin_user, q.merchant_id)
        if error:
            return error
        attributes = _always_attributes()
        return api_json_response(
            AdminAttributesResponse(
                items=[_attribute_row(attribute) for attribute in attributes],
                total=len(attributes),
            )
        )

    @http.route(
        "/api/merchant_store/admin/attributes",
        type="http",
        auth="public",
        methods=["POST", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminAttributeCreateBody)
    def admin_attributes_create(self, admin_user=None, body=None, **kwargs):
        _merchant, error = _resolved_merchant(
            admin_user,
            request.params.get("merchant_id"),
        )
        if error:
            return error
        try:
            attribute = request.env["product.attribute"].create(
                {
                    "name": body.name,
                    "display_type": body.display_type,
                    "create_variant": "always",
                }
            )
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        return api_json_response(_attribute_row(attribute), 201)

    @http.route(
        "/api/merchant_store/admin/attributes/<int:attribute_id>/values",
        type="http",
        auth="public",
        methods=["POST", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminAttributeValueCreateBody)
    def admin_attribute_values_create(
        self,
        attribute_id,
        admin_user=None,
        body=None,
        **kwargs,
    ):
        _merchant, error = _resolved_merchant(
            admin_user,
            request.params.get("merchant_id"),
        )
        if error:
            return error
        attribute = _find_always_attribute(attribute_id)
        if not attribute:
            return _not_found()
        vals = {
            "name": body.name,
            "attribute_id": attribute.id,
        }
        if body.html_color:
            vals["html_color"] = body.html_color
        try:
            value = request.env["product.attribute.value"].create(vals)
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        return api_json_response(_attribute_value_row(value), 201)

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>/attributes",
        type="http",
        auth="public",
        methods=["PUT", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminProductAttributesBody)
    def admin_product_attributes_put(
        self,
        product_id,
        admin_user=None,
        body=None,
        **kwargs,
    ):
        merchant, error = _resolved_merchant(
            admin_user,
            request.params.get("merchant_id"),
        )
        if error:
            return error
        product = find_admin_product(request.env, merchant, product_id)
        if not product:
            return _not_found()
        commands, line_error = _validated_attribute_lines(body.attribute_lines)
        if line_error:
            return line_error
        try:
            product.write({"attribute_line_ids": commands})
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        product.invalidate_recordset()
        return api_json_response(product_detail_response(product))

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>/variants",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminMerchantQuery)
    def admin_product_variants(
        self,
        product_id,
        admin_user=None,
        q=None,
        **kwargs,
    ):
        merchant, error = _resolved_merchant(admin_user, q.merchant_id)
        if error:
            return error
        product = find_admin_product(request.env, merchant, product_id)
        if not product:
            return _not_found()
        variants = _product_variants(product)
        return api_json_response(
            AdminVariantsResponse(
                items=[_variant_response(variant) for variant in variants],
                total=len(variants),
                merchant_id=merchant.id,
                product_tmpl_id=product.id,
            )
        )

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>/variants/<int:variant_id>",
        type="http",
        auth="public",
        methods=["PATCH", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminVariantPatchBody)
    def admin_product_variant_patch(
        self,
        product_id,
        variant_id,
        admin_user=None,
        body=None,
        **kwargs,
    ):
        merchant, error = _resolved_merchant(
            admin_user,
            request.params.get("merchant_id"),
        )
        if error:
            return error
        product = find_admin_product(request.env, merchant, product_id)
        if not product:
            return _not_found()
        variant = (
            request.env["product.product"]
            .with_context(active_test=False)
            .search(
                [
                    ("id", "=", variant_id),
                    ("product_tmpl_id", "=", product.id),
                ],
                limit=1,
            )
        )
        if not variant:
            return _not_found()
        data = body.model_dump(exclude_unset=True)
        vals = {}
        if "image_variant_1920" in data:
            vals["image_variant_1920"] = data["image_variant_1920"] or False
        try:
            if vals:
                variant.write(vals)
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        variant.invalidate_recordset()
        return api_json_response(_variant_response(variant))

    @http.route(
        "/api/merchant_store/admin/products/<int:product_id>/attribute-values",
        type="http",
        auth="public",
        methods=["PATCH", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_json_body(AdminProductAttributeValuesPatchBody)
    def admin_product_attribute_values_patch(
        self,
        product_id,
        admin_user=None,
        body=None,
        **kwargs,
    ):
        merchant, error = _resolved_merchant(
            admin_user,
            request.params.get("merchant_id"),
        )
        if error:
            return error
        product = find_admin_product(request.env, merchant, product_id)
        if not product:
            return _not_found()
        Ptav = request.env["product.template.attribute.value"]
        to_write = []
        for item in body.attribute_values:
            ptav = Ptav.search(
                [
                    ("id", "=", item.id),
                    ("product_tmpl_id", "=", product.id),
                ],
                limit=1,
            )
            if not ptav:
                return _not_found()
            to_write.append((ptav, item.price_extra))
        try:
            for ptav, price_extra in to_write:
                ptav.write({"price_extra": price_extra})
        except (AccessError, UserError, ValidationError) as exc:
            return _validation(str(exc))
        product.invalidate_recordset()
        return api_json_response(product_detail_response(product))
