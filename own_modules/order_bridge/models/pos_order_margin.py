# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools.float_utils import float_is_zero

from odoo.addons.order_bridge.utils.margin import (
    MARGIN_HELP,
    MARKUP_HELP,
    markup_percent,
)


class PosOrder(models.Model):
    _inherit = 'pos.order'

    margin_percent = fields.Float(
        string='Margen bruto (%)',
        help=MARGIN_HELP,
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_markup_percent',
        digits=(12, 4),
        help=MARKUP_HELP,
    )
    markup_percent_defined = fields.Boolean(
        compute='_compute_markup_percent',
    )

    @api.depends('margin', 'lines.total_cost', 'is_total_cost_computed', 'currency_id')
    def _compute_markup_percent(self):
        for order in self:
            cost = 0.0
            if order.is_total_cost_computed:
                cost = sum(order.lines.mapped('total_cost'))
            rounding = order.currency_id.rounding if order.currency_id else 0.01
            defined = not float_is_zero(cost, precision_rounding=rounding)
            order.markup_percent_defined = defined
            order.markup_percent = (
                markup_percent(order.margin, cost) if defined else 0.0
            )


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    margin_percent = fields.Float(
        string='Margen bruto (%)',
        help=MARGIN_HELP,
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_markup_percent',
        digits=(12, 4),
        help=MARKUP_HELP,
    )
    markup_percent_defined = fields.Boolean(
        compute='_compute_markup_percent',
    )

    @api.depends('margin', 'total_cost', 'currency_id')
    def _compute_markup_percent(self):
        for line in self:
            rounding = line.currency_id.rounding if line.currency_id else 0.01
            defined = not float_is_zero(line.total_cost, precision_rounding=rounding)
            line.markup_percent_defined = defined
            line.markup_percent = (
                markup_percent(line.margin, line.total_cost) if defined else 0.0
            )
