# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

from odoo.addons.order_bridge.utils.margin import (
    MARGIN_HELP,
    MARKUP_HELP,
    gross_margin_percent,
    markup_percent,
)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    margin_percent = fields.Float(
        string='Margen bruto (%)',
        compute='_compute_margin_metrics',
        groups='base.group_user',
        help=(
            MARGIN_HELP
            + ' En plantillas con varias variantes se calcula con el precio '
            'de la plantilla y el costo promedio de las variantes.'
        ),
    )
    margin_percent_defined = fields.Boolean(
        compute='_compute_margin_metrics',
        groups='base.group_user',
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_margin_metrics',
        groups='base.group_user',
        help=(
            MARKUP_HELP
            + ' En plantillas con varias variantes se calcula con el precio '
            'de la plantilla y el costo promedio de las variantes.'
        ),
    )
    markup_percent_defined = fields.Boolean(
        compute='_compute_margin_metrics',
        groups='base.group_user',
    )

    def _get_margin_sale_price(self):
        self.ensure_one()
        return self.list_price

    def _get_margin_cost(self):
        """Template cost is empty when variants have different costs."""
        self.ensure_one()
        variants = self.product_variant_ids
        if len(variants) <= 1:
            return self.standard_price
        costs = variants.mapped('standard_price')
        if len(set(costs)) == 1:
            return costs[0]
        return sum(costs) / len(costs)

    @api.depends(
        'list_price',
        'standard_price',
        'product_variant_ids.lst_price',
        'product_variant_ids.standard_price',
    )
    def _compute_margin_metrics(self):
        for product in self:
            sale = product._get_margin_sale_price()
            cost = product._get_margin_cost()
            profit = sale - cost
            product.margin_percent_defined = bool(sale)
            product.margin_percent = gross_margin_percent(profit, sale)
            product.markup_percent_defined = bool(cost)
            product.markup_percent = markup_percent(profit, cost)


class ProductProduct(models.Model):
    _inherit = 'product.product'

    margin_percent = fields.Float(
        string='Margen bruto (%)',
        compute='_compute_margin_metrics',
        groups='base.group_user',
        help=MARGIN_HELP,
    )
    margin_percent_defined = fields.Boolean(
        compute='_compute_margin_metrics',
        groups='base.group_user',
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_margin_metrics',
        groups='base.group_user',
        help=MARKUP_HELP,
    )
    markup_percent_defined = fields.Boolean(
        compute='_compute_margin_metrics',
        groups='base.group_user',
    )

    def _get_margin_sale_price(self):
        self.ensure_one()
        return self.lst_price

    @api.depends('lst_price', 'standard_price')
    def _compute_margin_metrics(self):
        for product in self:
            sale = product._get_margin_sale_price()
            cost = product.standard_price
            profit = sale - cost
            product.margin_percent_defined = bool(sale)
            product.margin_percent = gross_margin_percent(profit, sale)
            product.markup_percent_defined = bool(cost)
            product.markup_percent = markup_percent(profit, cost)
