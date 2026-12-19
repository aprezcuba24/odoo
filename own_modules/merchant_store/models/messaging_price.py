# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MerchantStoreMessagingPrice(models.Model):
    _name = 'merchant_store.messaging_price'
    _description = 'Tarifa de mensajería por barrio (Comercios)'
    _order = 'neighborhood_id, id'
    _check_company_auto = True

    merchant_id = fields.Many2one(
        'merchant_store.merchant',
        string='Comerciante',
        required=True,
        ondelete='cascade',
        index=True,
        check_company=True,
    )
    neighborhood_id = fields.Many2one(
        'order_bridge.neighborhood',
        string='Barrio',
        required=True,
        ondelete='restrict',
        index=True,
        check_company=True,
    )
    municipality_id = fields.Many2one(
        'order_bridge.municipality',
        string='Municipio',
        related='neighborhood_id.municipality_id',
        readonly=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        related='merchant_id.company_id',
        store=True,
        readonly=True,
        index=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        related='merchant_id.company_id.currency_id',
        readonly=True,
    )
    price = fields.Monetary(
        string='Precio',
        required=True,
        default=0.0,
        currency_field='currency_id',
    )
    negotiable = fields.Boolean(
        string='Envío a negociar',
        default=False,
        help='Si está marcado, el envío se negocia después de recibir la orden '
        '(el precio no aplica y se fuerza a 0).',
    )

    _merchant_neighborhood_unique = models.Constraint(
        'unique(merchant_id, neighborhood_id)',
        'Ya existe una tarifa de mensajería para este barrio en este comerciante.',
    )

    @api.onchange('negotiable')
    def _onchange_negotiable(self):
        if self.negotiable:
            self.price = 0.0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('negotiable'):
                vals['price'] = 0.0
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        if vals.get('negotiable'):
            vals['price'] = 0.0
        elif 'negotiable' not in vals and 'price' in vals:
            # Keep price at 0 for records already marked negotiable.
            negotiable_recs = self.filtered('negotiable')
            if negotiable_recs and negotiable_recs == self:
                vals['price'] = 0.0
        return super().write(vals)

    @api.constrains('price')
    def _check_price_non_negative(self):
        for rec in self:
            if rec.price < 0:
                raise ValidationError(
                    _('El precio de mensajería no puede ser negativo.')
                )
