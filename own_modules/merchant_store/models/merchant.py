# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models


class MerchantStoreMerchant(models.Model):
    _name = 'merchant_store.merchant'
    _description = 'Comerciante externo'
    _order = 'name, id'
    _check_company_auto = True

    name = fields.Char(required=True, index=True)
    description = fields.Text(string='Descripción')
    logo = fields.Image(string='Logo')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        ondelete='cascade',
        index=True,
        default=lambda self: self.env.company,
    )
    messaging_price_ids = fields.One2many(
        'merchant_store.messaging_price',
        'merchant_id',
        string='Tarifas de mensajería',
    )

    @api.depends_context('merchant_store_show_inactive')
    def _compute_display_name(self):
        super()._compute_display_name()
        if not self.env.context.get('merchant_store_show_inactive'):
            return
        for merchant in self:
            if merchant.active or not merchant.name:
                continue
            merchant.display_name = _('%s (deshabilitado)', merchant.name)

    def get_messaging_terms(self, neighborhood):
        """Return ``(price, negotiable)`` for ``neighborhood``.

        Missing tariff -> ``(0.0, False)``. Negotiable tariff -> price forced to 0.
        """
        self.ensure_one()
        if not neighborhood:
            return 0.0, False
        neighborhood_id = neighborhood.id if hasattr(neighborhood, 'id') else int(neighborhood)
        row = self.env['merchant_store.messaging_price'].sudo().search(
            [
                ('merchant_id', '=', self.id),
                ('neighborhood_id', '=', neighborhood_id),
            ],
            limit=1,
        )
        if not row:
            return 0.0, False
        if row.negotiable:
            return 0.0, True
        return float(row.price), False

    def get_messaging_price(self, neighborhood):
        """Return messaging fee for ``neighborhood`` (or 0.0 if not configured)."""
        price, _negotiable = self.get_messaging_terms(neighborhood)
        return price

    def _can_return_content(self, field_name=None, access_token=None):
        """Allow public ``/web/image`` for logos of active merchants (same company)."""
        if field_name not in ('logo', 'logo_128', 'logo_256', 'logo_512'):
            return super()._can_return_content(field_name, access_token)
        self.ensure_one()
        rec = self.sudo()
        if not rec.active or not rec.logo:
            return False
        if rec.company_id != self.env.company:
            return False
        return True
