# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields
from odoo.exceptions import UserError


def currency_has_rate(env, currency, company) -> bool:
    """Return True if ``currency`` has a configured rate for ``company`` (or is its base currency)."""
    if not currency or not company:
        return False
    if currency == company.currency_id:
        return True
    Rate = env['res.currency.rate'].sudo()
    return bool(
        Rate.search_count([
            ('currency_id', '=', currency.id),
            ('company_id', 'in', (False, company.root_id.id)),
        ])
    )


def can_convert_currency(env, from_currency, to_currency, company) -> bool:
    """Return True if converting between ``from_currency`` and ``to_currency`` has rates configured."""
    if not from_currency or not to_currency:
        return False
    if from_currency == to_currency:
        return True
    return currency_has_rate(env, from_currency, company) and currency_has_rate(
        env, to_currency, company
    )


def get_or_create_currency_pricelist(env, company, currency, partner=None):
    """Return a pricelist in ``currency`` for ``company``.

    Reuses the partner's pricelist when it already uses ``currency``; otherwise
    reuses or creates a plain list-price pricelist for ``(company, currency)``.
    """
    if partner:
        partner_pl = partner.sudo().with_company(company).property_product_pricelist
        if partner_pl and partner_pl.currency_id == currency:
            return partner_pl

    Pricelist = env['product.pricelist'].sudo().with_company(company)
    existing = Pricelist.search(
        [
            ('company_id', '=', company.id),
            ('currency_id', '=', currency.id),
            ('item_ids', '=', False),
            ('active', '=', True),
        ],
        order='id',
        limit=1,
    )
    if existing:
        return existing

    return Pricelist.create({
        'name': f'Precio {currency.name}',
        'currency_id': currency.id,
        'company_id': company.id,
    })


def checkout_currency_payload(env, company) -> dict:
    """Build payload for ``GET /api/order_bridge/checkout-currency``."""
    company = company.sudo()
    company_curr = company.currency_id
    gateway_curr = company._order_bridge_gateway_currency()
    today = fields.Date.context_today(company)
    Currency = env['res.currency'].sudo()

    factors: dict[str, float] = {}
    for cur in Currency.search([('active', '=', True)], order='name, id'):
        if not cur.name:
            continue
        if cur == gateway_curr:
            factors[cur.name] = 1.0
        elif can_convert_currency(env, cur, gateway_curr, company):
            rate = Currency._get_conversion_rate(cur, gateway_curr, company, today)
            factors[cur.name] = float(rate)

    return {
        'company_currency': company_curr.name if company_curr else '',
        'gateway_currency': gateway_curr.name if gateway_curr else '',
        'factors': factors,
    }


def resolve_order_currency_and_pricelist(
    env,
    company,
    partner,
    products,
    payment_method: str = 'offline',
):
    """Validate currencies for ``products`` and return ``(target_currency, pricelist)``.

    - ``offline``: all products must share the same price currency; no FX conversion.
    - ``gateway``: target currency is ``company._order_bridge_gateway_currency()``;
      requires ``payment_gateway``, Stripe currency support, and FX rates for every
      product currency.
    """
    currencies = []
    seen_ids = set()
    for product in products:
        cur = product.currency_id or company.currency_id
        if cur and cur.id not in seen_ids:
            seen_ids.add(cur.id)
            currencies.append(cur)

    if not currencies:
        target_currency = company.currency_id
    elif payment_method == 'offline':
        if len(currencies) > 1:
            codes = ', '.join(sorted(c.name for c in currencies if c.name))
            raise UserError(
                f'No se pueden mezclar monedas en la misma llamada sin pasarela: {codes}.'
            )
        target_currency = currencies[0]
    elif payment_method == 'gateway':
        if 'payment_gateway.payment.attempt' not in env:
            raise UserError('La pasarela de pago no está instalada.')
        target_currency = company._order_bridge_gateway_currency()
        from odoo.addons.payment_gateway.services.currency import (
            UnsupportedStripeCurrency,
            assert_stripe_currency,
        )

        try:
            assert_stripe_currency(target_currency.name if target_currency else None)
        except UnsupportedStripeCurrency as exc:
            raise UserError(str(exc)) from exc

        for src_cur in currencies:
            if not can_convert_currency(env, src_cur, target_currency, company):
                raise UserError(
                    f'No hay tasa de cambio configurada para convertir '
                    f'{src_cur.name} a {target_currency.name}.'
                )
    else:
        raise UserError(f'Método de pago no soportado: {payment_method}.')

    pricelist = get_or_create_currency_pricelist(
        env, company, target_currency, partner=partner
    )
    return target_currency, pricelist
