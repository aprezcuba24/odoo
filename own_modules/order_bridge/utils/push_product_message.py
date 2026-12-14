# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Texto, payload y envío postcommit FCM para «Producto disponible»."""

from __future__ import annotations

import logging
import re

from odoo import SUPERUSER_ID, _, api
from odoo.modules.registry import Registry
from odoo.tools.misc import formatLang

from odoo.addons.order_bridge.utils.order_stock import (
    filter_available_products,
    get_catalog_warehouse,
)
from odoo.addons.order_bridge.utils.serialization import group_products_by_template


_logger = logging.getLogger(__name__)

_POSTCOMMIT_KEY = 'order_bridge.product_available_push'
_DESC_MAX_LEN = 80


def _truncate_description(raw: str | bool | None, max_len: int = _DESC_MAX_LEN) -> str:
    if not raw:
        return ''
    cleaned = re.sub(r'\s+', ' ', str(raw)).strip()
    if not cleaned:
        return ''
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + '…'


def format_product_available_push(
    template,
    representative_variant,
    variants=None,
) -> tuple[str, str, dict[str, str]]:
    """Devuelve (title, body, data) para FCM cuando un producto entra al catálogo."""
    title = _('Producto disponible')
    variant_list = list(variants) if variants else [representative_variant]
    prices = [float(v.lst_price or 0.0) for v in variant_list]
    min_price = min(prices)
    max_price = max(prices)
    currency = (
        template.price_currency_id
        or representative_variant.currency_id
        or template.currency_id
    )
    formatted_price = formatLang(template.env, min_price, currency_obj=currency)
    if max_price > min_price:
        price_part = _('desde %s') % formatted_price
    else:
        price_part = formatted_price

    parts = [template.name or representative_variant.display_name or '', price_part]
    if template.categ_id and template.categ_id.name:
        parts.append(template.categ_id.name)
    body = ' · '.join(p for p in parts if p)

    desc = _truncate_description(template.description_sale)
    if desc:
        body = f'{body} — {desc}'

    product_id = representative_variant.id
    data = {
        'type': 'product_available',
        'product_id': str(product_id),
        'route': f'/{product_id}',
    }
    return title, body, data


def _dispatch_product_available_push(env, template_id: int, company_id: int | None):
    template = env['product.template'].sudo().browse(template_id).exists()
    if not template or not (
        template.order_bridge_visible and template.sale_ok and template.active
    ):
        return

    Company = env['res.company'].sudo()
    if company_id:
        companies = Company.browse(company_id).exists()
    elif template.company_id:
        companies = template.company_id
    else:
        companies = Company.search([('active', '=', True)])

    Device = env['order_bridge.device'].sudo()
    Fcm = env['order_bridge.fcm']

    for company in companies:
        if template.company_id and template.company_id != company:
            continue
        product_domain = company._order_bridge_product_domain()
        Product = env['product.product'].sudo().with_company(company)
        variants = Product.search(
            list(product_domain) + [('product_tmpl_id', '=', template.id)],
            order='id',
        )
        if not variants:
            continue
        stock_installed, warehouse, precision = get_catalog_warehouse(env, company)
        available = filter_available_products(
            variants, stock_installed, warehouse, precision,
        )
        if not available:
            continue

        partner_ids = Device.order_bridge_apk_partner_ids_for_company(company.id)
        if not partner_ids:
            continue

        # Same representative as the catalog list row (lowest sellable variant id).
        groups = group_products_by_template(available)
        if not groups:
            continue
        representative, variant_list = groups[0]
        title, body, data = format_product_available_push(
            template.with_company(company),
            representative,
            variants=variant_list,
        )
        try:
            Fcm.send_to_partner_ids(
                partner_ids,
                title,
                body,
                data=data,
                active_devices_only=False,
            )
        except Exception:
            _logger.exception(
                'order_bridge: push product_available falló template_id=%s company_id=%s',
                template_id,
                company.id,
            )


def _deduplicate_candidates(
    candidates: set[tuple[int, int | None]],
) -> list[tuple[int, int | None]]:
    """Si (tmpl_id, None) está presente, omite entradas específicas de compañía para ese tmpl_id."""
    global_tmpls = {tmpl_id for tmpl_id, comp_id in candidates if comp_id is None}
    filtered = [
        (tmpl_id, comp_id)
        for tmpl_id, comp_id in candidates
        if comp_id is None or tmpl_id not in global_tmpls
    ]
    return sorted(filtered, key=lambda pair: (pair[0], pair[1] or 0))


def schedule_product_available_push(env, template_id: int, company_id: int | None = None):
    """Programa el push tras commit, deduplicando candidatos en la misma transacción."""
    if not template_id:
        return
    postcommit = env.cr.postcommit
    pending = postcommit.data.get(_POSTCOMMIT_KEY)
    if pending is None:
        pending = set()
        postcommit.data[_POSTCOMMIT_KEY] = pending
        dbname = env.cr.dbname

        @postcommit.add
        def _send_product_available_pushes():
            items = _deduplicate_candidates(pending)
            if not items:
                return
            with Registry(dbname).cursor() as cr:
                fresh_env = api.Environment(cr, SUPERUSER_ID, {})
                for tmpl_id, comp_id in items:
                    _dispatch_product_available_push(fresh_env, tmpl_id, comp_id)

    pending.add((int(template_id), int(company_id) if company_id else None))
