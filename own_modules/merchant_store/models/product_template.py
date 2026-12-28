# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import formatLang


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    merchant_id = fields.Many2one(
        'merchant_store.merchant',
        string='Comerciante',
        ondelete='restrict',
        index=True,
        check_company=True,
    )

    def _register_hook(self):
        super()._register_hook()
        # Cost stays off the admin HTTP contract. Create/write still reads
        # ``standard_price``, whose groups are limited to ``base.group_user``.
        api_groups = 'base.group_user,merchant_store.group_merchant_store_api'
        for model_name in ('product.template', 'product.product'):
            field = self.env[model_name]._fields.get('standard_price')
            if field is not None:
                field.groups = api_groups

    @api.onchange('merchant_id')
    def _onchange_merchant_id_company(self):
        """Set the product company from the merchant chosen in the form."""
        if self.merchant_id:
            self.company_id = self.merchant_id.company_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._merchant_store_apply_isolation_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        self._merchant_store_apply_isolation_vals(vals, records=self)
        return super().write(vals)

    @api.model
    def _merchant_store_apply_isolation_vals(self, vals, records=None):
        """Force company and store flags when the product belongs to a merchant."""
        if 'merchant_id' in vals:
            merchant_id = vals.get('merchant_id')
            if merchant_id:
                merchant = self.env['merchant_store.merchant'].browse(merchant_id)
                vals['company_id'] = merchant.company_id.id
                vals['order_bridge_visible'] = False
                vals['available_in_pos'] = False
            return

        if records is None or not records:
            return

        merchant_products = records.filtered('merchant_id')
        if not merchant_products or merchant_products != records:
            return

        vals['order_bridge_visible'] = False
        vals['available_in_pos'] = False
        companies = merchant_products.mapped('merchant_id.company_id')
        if len(companies) == 1:
            vals['company_id'] = companies.id

    def _merchant_store_products_markdown(self) -> str:
        """Build a WhatsApp-compatible Markdown list of merchant products."""
        merchant_products = self.filtered('merchant_id')
        if not merchant_products:
            return ''

        grouped = {}
        for product in merchant_products:
            grouped.setdefault(product.merchant_id, []).append(product)

        blocks = ['📣 *PRODUCTOS DE LA COMUNIDAD*']
        for merchant in sorted(grouped, key=lambda m: (m.name or '').lower()):
            lines = [f'*{merchant.name}*']
            products = sorted(grouped[merchant], key=lambda p: (p.name or '').lower())
            for product in products:
                currency = product.price_currency_id or product.currency_id
                price = formatLang(
                    self.env,
                    product.list_price or 0.0,
                    currency_obj=currency,
                )
                lines.append(f'👉 {product.name}  💰 {price}')
            blocks.append('\n'.join(lines))

        return '\n\n'.join(blocks)

    def action_merchant_store_copy_products_markdown(self):
        """Return a client action that copies selected merchant products as Markdown."""
        text = self._merchant_store_products_markdown()
        if not text:
            raise UserError(_('Seleccione al menos un producto de un comercio.'))
        return {
            'type': 'ir.actions.client',
            'tag': 'order_bridge.copy_to_clipboard',
            'params': {
                'text': text,
                'title': _('Productos copiados en Markdown'),
            },
        }

    def _can_return_content(self, field_name=None, access_token=None):
        """Allow public ``/web/image`` for active products of an active merchant."""
        if field_name in ('image_128', 'image_256', 'image_512'):
            self.ensure_one()
            tmpl = self.sudo()
            merchant = tmpl.merchant_id
            if merchant:
                if not (tmpl.sale_ok and tmpl.active and merchant.active):
                    return False
                if merchant.company_id != self.env.company:
                    return False
                return True
        return super()._can_return_content(field_name, access_token)
