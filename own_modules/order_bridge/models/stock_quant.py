# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.tools.float_utils import float_compare

from odoo.addons.order_bridge.utils.order_stock import get_catalog_warehouse
from odoo.addons.order_bridge.utils.push_product_message import (
    schedule_product_available_push,
)


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    @api.model
    def _update_available_quantity(
        self,
        product_id,
        location_id,
        quantity=False,
        reserved_quantity=False,
        lot_id=None,
        package_id=None,
        owner_id=None,
        in_date=None,
    ):
        product_wh = None
        company = None
        precision = 0
        should_check = False

        if (
            product_id
            and location_id
            and location_id.usage == 'internal'
            and product_id.is_storable
            and product_id.active
            and product_id.sale_ok
        ):
            tmpl = product_id.sudo().product_tmpl_id
            if tmpl.order_bridge_visible and tmpl.active and tmpl.sale_ok:
                warehouse = location_id.sudo().warehouse_id
                if warehouse and warehouse.company_id:
                    company = warehouse.company_id
                    if not tmpl.company_id or tmpl.company_id == company:
                        stock_installed, catalog_wh, precision = get_catalog_warehouse(
                            self.env, company,
                        )
                        if stock_installed and catalog_wh and catalog_wh.id == warehouse.id:
                            product_wh = (
                                product_id.sudo()
                                .with_company(company)
                                .with_context(warehouse_id=catalog_wh.id)
                            )
                            free_before = product_wh.free_qty
                            if float_compare(free_before, 0.0, precision_digits=precision) <= 0:
                                should_check = True

        result = super()._update_available_quantity(
            product_id,
            location_id,
            quantity=quantity,
            reserved_quantity=reserved_quantity,
            lot_id=lot_id,
            package_id=package_id,
            owner_id=owner_id,
            in_date=in_date,
        )

        if should_check and product_wh is not None and company is not None:
            product_wh.invalidate_recordset(['free_qty'])
            free_after = product_wh.free_qty
            if float_compare(free_after, 0.0, precision_digits=precision) > 0:
                schedule_product_available_push(
                    self.env, product_id.product_tmpl_id.id, company.id,
                )

        return result
