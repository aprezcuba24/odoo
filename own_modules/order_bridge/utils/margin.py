# Part of Odoo. See LICENSE file for full copyright and licensing details.

MARGIN_HELP = (
    'Porcentaje de la ganancia respecto al precio de venta '
    '(Ganancia / Precio de venta). Indica qué parte de cada peso '
    'vendido es ganancia. Con costo 80 y venta 100, es 20%.'
)
MARKUP_HELP = (
    'Porcentaje de la ganancia respecto al costo (Ganancia / Costo). '
    'Indica qué por ciento representa la ganancia del costo. '
    'Con costo 80 y venta 100, es 25%.'
)


def gross_margin_percent(profit, sale, scale=1.0):
    '''Return profit / sale, optionally scaled (1.0 for ratio, 100.0 for %).'''
    if not sale:
        return 0.0
    return profit / sale * scale


def markup_percent(profit, cost, scale=1.0):
    '''Return profit / cost, optionally scaled (1.0 for ratio, 100.0 for %).'''
    if not cost:
        return 0.0
    return profit / cost * scale


def sale_line_cost(line):
    '''Cost used by sale_margin for a sales order line.'''
    if line.qty_delivered and not line.product_uom_qty:
        return line.purchase_price * line.qty_delivered
    return line.purchase_price * line.product_uom_qty
