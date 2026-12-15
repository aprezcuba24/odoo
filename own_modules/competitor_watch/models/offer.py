# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class CompetitorWatchOffer(models.Model):
    _name = 'competitor_watch.offer'
    _description = 'Oferta de competencia'
    _order = 'name, id'
    _check_company_auto = True

    report_id = fields.Many2one(
        'competitor_watch.report',
        string='Reporte',
        required=True,
        ondelete='cascade',
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        ondelete='cascade',
        index=True,
    )
    name = fields.Char(required=True)
    price = fields.Float(digits=(16, 4), required=True)
    currency = fields.Char(string='Moneda', required=True, size=8)
    url = fields.Char(string='URL')
    external_id = fields.Char(string='Identificador externo', required=True, index=True)
    barcode = fields.Char(string='Código de barras')

    _offer_external_id_uniq = models.Constraint(
        'unique(report_id, external_id)',
        'El identificador externo debe ser único dentro del reporte.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalize_offer_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        self._normalize_offer_vals(vals)
        return super().write(vals)

    @api.model
    def _normalize_offer_vals(self, vals):
        if 'currency' in vals and vals['currency']:
            vals['currency'] = str(vals['currency']).strip().upper()
        if 'external_id' in vals and vals['external_id']:
            vals['external_id'] = str(vals['external_id']).strip()
        if 'barcode' in vals and vals['barcode']:
            vals['barcode'] = str(vals['barcode']).strip()
        if 'name' in vals and vals['name']:
            vals['name'] = str(vals['name']).strip()

    @api.constrains('price')
    def _check_price(self):
        for offer in self:
            if offer.price < 0:
                raise ValidationError('El precio de la oferta no puede ser negativo.')

    @api.constrains('currency')
    def _check_currency(self):
        for offer in self:
            if not (offer.currency or '').strip():
                raise ValidationError('La moneda de la oferta no puede estar vacía.')

    @api.constrains('external_id')
    def _check_external_id(self):
        for offer in self:
            if not (offer.external_id or '').strip():
                raise ValidationError(
                    'El identificador externo de la oferta no puede estar vacío.'
                )
