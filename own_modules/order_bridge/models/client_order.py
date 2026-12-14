# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class OrderBridgeClientOrder(models.Model):
    """Idempotency keys that map an APK checkout onto an existing sale.order.

    The first ``client_order_id`` / ``client_checkout_id`` stays on the sale order.
    Later checkouts that append lines register here so retries return the same
    order without adding quantities again. One key may point at several merchant
    suborders from the same checkout.
    """

    _name = 'order_bridge.client_order'
    _description = 'Clave de idempotencia de pedido (Tienda Apk)'
    _order = 'id desc'

    device_id = fields.Many2one(
        'order_bridge.device',
        string='Dispositivo',
        required=True,
        ondelete='cascade',
        index=True,
    )
    client_key = fields.Char(
        string='Id. checkout cliente',
        required=True,
        index=True,
        help='client_order_id o client_checkout_id enviado por la APK.',
    )
    order_id = fields.Many2one(
        'sale.order',
        string='Pedido',
        required=True,
        ondelete='cascade',
        index=True,
    )
    company_id = fields.Many2one(
        related='order_id.company_id',
        store=True,
        readonly=True,
    )

    _order_bridge_client_order_device_key_order_unique = models.Constraint(
        'unique(device_id, client_key, order_id)',
        'Ya existe esa clave de idempotencia para este pedido y dispositivo.',
    )
