# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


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
    category_external_id = fields.Char(string='Categoría externa', index=True)
    category_name = fields.Char(string='Categoría')
    equivalence_id = fields.Many2one(
        'competitor_watch.equivalence',
        string='Equivalencia',
        ondelete='set null',
        copy=False,
    )
    product_id = fields.Many2one(
        'product.product',
        string='Producto propio',
        compute='_compute_match_fields',
        inverse='_inverse_product_id',
        domain="[('sale_ok', '=', True), ('active', '=', True), '|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    match_state = fields.Selection(
        related='equivalence_id.state',
        string='Estado equivalencia',
        readonly=True,
    )
    match_reason = fields.Selection(
        related='equivalence_id.reason',
        string='Motivo',
        readonly=True,
    )
    own_price = fields.Float(
        related='equivalence_id.own_price',
        string='Precio propio',
        readonly=True,
    )
    own_cost = fields.Float(
        related='equivalence_id.own_cost',
        string='Costo',
        readonly=True,
    )
    own_currency = fields.Char(
        related='equivalence_id.own_currency',
        string='Moneda propia',
        readonly=True,
    )
    margin_percent = fields.Float(
        related='equivalence_id.margin_percent',
        string='Margen bruto',
        readonly=True,
    )
    margin_percent_defined = fields.Boolean(
        related='equivalence_id.margin_percent_defined',
        string='Margen bruto definido',
        readonly=True,
    )
    competitor_margin_percent = fields.Float(
        related='equivalence_id.competitor_margin_percent',
        string='Margen bruto al precio competidor',
        readonly=True,
    )
    competitor_margin_defined = fields.Boolean(
        related='equivalence_id.competitor_margin_defined',
        string='Margen bruto competidor definido',
        readonly=True,
    )
    markup_percent = fields.Float(
        related='equivalence_id.markup_percent',
        string='Recargo sobre el costo',
        readonly=True,
    )
    markup_percent_defined = fields.Boolean(
        related='equivalence_id.markup_percent_defined',
        string='Recargo sobre el costo definido',
        readonly=True,
    )
    competitor_markup_percent = fields.Float(
        related='equivalence_id.competitor_markup_percent',
        string='Recargo sobre el costo al precio competidor',
        readonly=True,
    )
    competitor_markup_defined = fields.Boolean(
        related='equivalence_id.competitor_markup_defined',
        string='Recargo competidor definido',
        readonly=True,
    )

    _offer_external_id_uniq = models.Constraint(
        'unique(report_id, external_id)',
        'El identificador externo debe ser único dentro del reporte.',
    )

    @api.depends('equivalence_id', 'equivalence_id.product_id')
    def _compute_match_fields(self):
        for offer in self:
            offer.product_id = offer.equivalence_id.product_id

    def _inverse_product_id(self):
        Equivalence = self.env['competitor_watch.equivalence']
        for offer in self:
            eq = offer.equivalence_id
            if not eq:
                if not offer.product_id:
                    continue
                eq = Equivalence.create({
                    'offer_id': offer.id,
                    'company_id': offer.company_id.id,
                    'product_id': offer.product_id.id,
                    'state': 'suggested',
                    'reason': 'manual',
                })
                offer.equivalence_id = eq
                continue
            eq.write({'product_id': offer.product_id.id if offer.product_id else False})

    def _ensure_equivalence(self):
        self.ensure_one()
        if self.equivalence_id:
            return self.equivalence_id
        eq = self.env['competitor_watch.equivalence'].create({
            'offer_id': self.id,
            'company_id': self.company_id.id,
            'product_id': self.product_id.id if self.product_id else False,
            'state': 'suggested',
            'reason': 'manual',
        })
        self.equivalence_id = eq
        return eq

    def action_confirm_equivalence(self):
        for offer in self:
            if not offer.product_id and not offer.equivalence_id:
                raise UserError(_('Seleccione un producto propio antes de confirmar.'))
            eq = offer._ensure_equivalence()
            if offer.product_id and eq.product_id != offer.product_id:
                eq.product_id = offer.product_id
            eq.action_confirm()
        return True

    def action_reject_equivalence(self):
        for offer in self:
            offer._ensure_equivalence().action_reject()
        return True

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id=view_id, view_type=view_type, **options)
        if 'merchant_id' in self.env['product.template']._fields:
            for node in arch.iter('field'):
                if node.get('name') == 'product_id':
                    node.set(
                        'domain',
                        "[('sale_ok', '=', True), ('active', '=', True), "
                        "'|', ('company_id', '=', False), ('company_id', '=', company_id), "
                        "('merchant_id', '=', False)]",
                    )
        return arch, view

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
        if 'category_external_id' in vals and vals['category_external_id']:
            vals['category_external_id'] = str(vals['category_external_id']).strip()
        if 'category_name' in vals and vals['category_name']:
            vals['category_name'] = str(vals['category_name']).strip()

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
