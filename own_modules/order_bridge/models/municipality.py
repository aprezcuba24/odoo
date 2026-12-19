# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class OrderBridgeMunicipality(models.Model):
    _name = 'order_bridge.municipality'
    _description = 'Municipio (Tienda Apk)'
    _order = 'name, id'
    _check_company_auto = True

    name = fields.Char(required=True)
    description = fields.Text()
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        ondelete='cascade',
        index=True,
        default=lambda self: self.env.company,
    )
    neighborhood_ids = fields.One2many(
        'order_bridge.neighborhood', 'municipality_id', string='Barrios'
    )

    _company_name_unique = models.Constraint(
        'unique(company_id, name)',
        'Ya existe un municipio con ese nombre en esta compañía.',
    )

    def _order_bridge_is_referenced(self):
        self.ensure_one()
        Address = self.env['order_bridge.partner_address'].sudo()
        Snapshot = self.env['order_bridge.order_address_snapshot'].sudo()
        if Address.search_count([('municipality_id', '=', self.id)]):
            return True
        if Snapshot.search_count([('municipality_id', '=', self.id)]):
            return True
        neighborhoods = self.with_context(active_test=False).neighborhood_ids
        return any(nbh._order_bridge_is_referenced() for nbh in neighborhoods)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_if_used(self):
        for rec in self:
            neighborhoods = rec.with_context(active_test=False).neighborhood_ids
            if neighborhoods:
                raise UserError(
                    _(
                        'No se puede eliminar el municipio mientras tenga barrios. '
                        'Elimine primero los barrios o desactive el municipio.'
                    )
                )
            if rec._order_bridge_is_referenced():
                raise UserError(
                    _(
                        'No se puede eliminar el municipio porque ya está en uso. '
                        'Desactívelo en su lugar.'
                    )
                )


class OrderBridgeNeighborhood(models.Model):
    _name = 'order_bridge.neighborhood'
    _description = 'Barrio (Tienda Apk)'
    _order = 'name, id'
    _check_company_auto = True

    name = fields.Char(required=True)
    description = fields.Text()
    active = fields.Boolean(default=True)
    municipality_id = fields.Many2one(
        'order_bridge.municipality',
        required=True,
        ondelete='restrict',
        index=True,
        check_company=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        related='municipality_id.company_id',
        store=True,
        readonly=True,
        index=True,
    )

    _municipality_name_unique = models.Constraint(
        'unique(municipality_id, name)',
        'Ya existe un barrio con ese nombre en este municipio.',
    )

    @api.constrains('municipality_id', 'company_id')
    def _check_municipality_company(self):
        for rec in self:
            municipality = rec.municipality_id
            if municipality and rec.company_id and municipality.company_id != rec.company_id:
                raise ValidationError(
                    _('El barrio debe pertenecer a un municipio de la misma compañía.')
                )

    def _order_bridge_is_referenced(self):
        self.ensure_one()
        Address = self.env['order_bridge.partner_address'].sudo()
        Snapshot = self.env['order_bridge.order_address_snapshot'].sudo()
        if Address.search_count([('neighborhood_id', '=', self.id)]):
            return True
        if Snapshot.search_count([('neighborhood_id', '=', self.id)]):
            return True
        if 'merchant_store.messaging_price' in self.env:
            Price = self.env['merchant_store.messaging_price'].sudo()
            if Price.search_count([('neighborhood_id', '=', self.id)]):
                return True
        return False

    @api.ondelete(at_uninstall=False)
    def _unlink_except_if_used(self):
        for rec in self:
            if rec._order_bridge_is_referenced():
                raise UserError(
                    _(
                        'No se puede eliminar el barrio porque ya está en uso. '
                        'Desactívelo en su lugar.'
                    )
                )
