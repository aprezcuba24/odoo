# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Formato Markdown legacy para notificaciones Telegram de compras en comercios."""

from __future__ import annotations

from odoo.addons.order_bridge.utils.order_contact import delivery_address_text, order_phone
from odoo.addons.order_bridge.utils.telegram_client import (
    escape_markdown,
    format_money,
    format_qty,
)


def _format_merchant_order_message(order, *, title: str) -> str:
    """Construye el texto del mensaje de una suborden de comercio con etiquetas en negrita (*...*)."""
    merchant_name = escape_markdown(order.merchant_id.name or '')
    ref = escape_markdown(order.name or '')
    client = escape_markdown(order.partner_id.name or '')
    phone = escape_markdown(order_phone(order))
    address = escape_markdown(delivery_address_text(order))

    lines = order.order_line.filtered(lambda l: not l.display_type and l.product_id)
    product_lines = []
    for line in lines:
        product = line.product_id.with_context(display_default_code=False)
        name = escape_markdown(product.display_name)
        qty = format_qty(order, line.product_uom_qty)
        price_unit = format_money(order, line.price_unit)
        subtotal = format_money(order, line.price_subtotal)
        product_lines.append(f'👉 {name}: {qty} x {price_unit} = {subtotal}')

    products_block = '\n'.join(product_lines) if product_lines else escape_markdown('-')
    currency = escape_markdown(order.currency_id.name or '')
    total = format_money(order, order.amount_total)
    if order.messaging_fee_negotiable and not order.messaging_fee:
        messaging_fee_line = '*Envío:* A negociar'
        grand_total_line = f'*Monto total:* {total} + envío'
    else:
        messaging_fee = format_money(order, order.messaging_fee)
        grand_total = format_money(order, order.amount_total_with_messaging)
        messaging_fee_line = f'*Envío:* {messaging_fee}'
        grand_total_line = f'*Monto total:* {grand_total}'

    linked_line = ''
    if order.order_bridge_order_id:
        linked_ref = escape_markdown(order.order_bridge_order_id.name or '')
        linked_line = f'*Pedido de la tienda:* {linked_ref}\n'

    digital_payment_block = ''
    if order.order_bridge_digital_payment:
        digital_payment_block = '\n💳 *PAGO DIGITAL*\n'

    return (
        f'{title}\n'
        '\n'
        f'*Comercio:* {merchant_name}\n'
        f'*Orden:* {ref}\n'
        f'{linked_line}'
        f'*Cliente:* {client}\n'
        f'*Teléfono:* {phone}\n'
        f'*Dirección:* {address}\n'
        f'*Moneda:* {currency}\n'
        f'{digital_payment_block}'
        '\n'
        '*Productos de este comercio*\n'
        f'{products_block}\n'
        '\n'
        f'*Total de este comercio:* {total}\n'
        f'{messaging_fee_line}\n'
        f'{grand_total_line}'
    )


def format_merchant_order_created_message(order) -> str:
    """Mensaje de Telegram para una suborden de comercio recién creada."""
    return _format_merchant_order_message(order, title='*🏪 Compra en comercio*')


def format_merchant_order_updated_message(order) -> str:
    """Mensaje de Telegram cuando se agregan productos a una suborden en revisión."""
    return _format_merchant_order_message(order, title='*🏪 Actualización de orden*')
