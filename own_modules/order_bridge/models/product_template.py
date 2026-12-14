# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

from odoo.addons.order_bridge.utils.push_product_message import (
    schedule_product_available_push,
)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    order_bridge_visible = fields.Boolean(
        string='Visible en Tienda Apk',
        help='Si está activo, las variantes de este producto pueden aparecer en el catálogo público de Tienda Apk y pedirse por la API (según empresa y reglas de venta).',
        default=False,
    )
    price_currency_id = fields.Many2one(
        'res.currency',
        string='Moneda del precio',
        default=lambda self: self._default_price_currency_id(),
        help='Moneda en la que se expresa el precio de venta en Tienda Apk y Comercios. Si está vacía se usa la moneda de la compañía.',
    )

    @api.model
    def _default_price_currency_id(self):
        return self.env.company.currency_id

    @api.depends('price_currency_id', 'company_id', 'company_id.currency_id')
    def _compute_currency_id(self):
        main_company = self.env['res.company']._get_main_company()
        for template in self:
            template.currency_id = (
                template.price_currency_id.id
                or template.company_id.sudo().currency_id.id
                or main_company.currency_id.id
            )

    @api.model_create_multi
    def create(self, vals_list):
        Company = self.env['res.company'].sudo()
        for vals in vals_list:
            if not vals.get('price_currency_id'):
                company_id = vals.get('company_id')
                company = Company.browse(company_id) if company_id else self.env.company
                if company and company.currency_id:
                    vals['price_currency_id'] = company.currency_id.id
        templates = super().create(vals_list)
        for tmpl in templates.filtered('order_bridge_visible'):
            schedule_product_available_push(
                self.env, tmpl.id, tmpl.company_id.id or None,
            )
        return templates

    def write(self, vals):
        newly_visible = self.browse()
        if vals.get('order_bridge_visible'):
            newly_visible = self.filtered(lambda t: not t.order_bridge_visible)
        res = super().write(vals)
        for tmpl in newly_visible.filtered('order_bridge_visible'):
            schedule_product_available_push(
                self.env, tmpl.id, tmpl.company_id.id or None,
            )
        # Attributes recreate variants (old ids may be archived); refresh the push route.
        if 'attribute_line_ids' in vals:
            for tmpl in self.filtered(
                lambda t: t.order_bridge_visible and t.sale_ok and t.active,
            ):
                schedule_product_available_push(
                    self.env, tmpl.id, tmpl.company_id.id or None,
                )
        return res

    def _can_return_content(self, field_name=None, access_token=None):
        """Allow public ``/web/image`` for Tienda Apk catalog main product images."""
        if field_name not in ('image_128', 'image_256', 'image_512'):
            return super()._can_return_content(field_name, access_token)
        self.ensure_one()
        tmpl = self.sudo()
        if not (tmpl.sale_ok and tmpl.active):
            return False
        if tmpl.company_id and tmpl.company_id != self.env.company:
            return False
        return bool(tmpl.order_bridge_visible)
