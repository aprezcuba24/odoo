# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

from odoo.addons.order_bridge.utils.margin import (
    MARGIN_HELP,
    MARKUP_HELP,
    markup_percent,
    sale_line_cost,
)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    margin_percent = fields.Float(
        string='Margen bruto (%)',
        help=MARGIN_HELP,
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_markup_percent',
        store=True,
        aggregator='avg',
        groups='base.group_user',
        help=MARKUP_HELP,
    )
    markup_percent_defined = fields.Boolean(
        compute='_compute_markup_percent',
        store=True,
        groups='base.group_user',
    )

    @api.depends(
        'margin',
        'order_line.purchase_price',
        'order_line.product_uom_qty',
        'order_line.qty_delivered',
        'order_line.margin',
    )
    def _compute_markup_percent(self):
        for order in self:
            cost = sum(sale_line_cost(line) for line in order.order_line)
            order.markup_percent_defined = bool(cost)
            order.markup_percent = markup_percent(order.margin, cost)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    margin_percent = fields.Float(
        string='Margen bruto (%)',
        help=MARGIN_HELP,
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_markup_percent',
        store=True,
        groups='base.group_user',
        help=MARKUP_HELP,
    )
    markup_percent_defined = fields.Boolean(
        compute='_compute_markup_percent',
        store=True,
        groups='base.group_user',
    )

    @api.depends('margin', 'purchase_price', 'product_uom_qty', 'qty_delivered')
    def _compute_markup_percent(self):
        for line in self:
            cost = sale_line_cost(line)
            line.markup_percent_defined = bool(cost)
            line.markup_percent = markup_percent(line.margin, cost)
