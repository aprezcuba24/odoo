# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class CompanyOnboardingCompanyMixin(models.AbstractModel):
    _name = 'company.onboarding.company.mixin'
    _description = 'Asignar company_id a env.company si falta'

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        index=True,
        default=lambda self: self._default_company_id(),
    )

    @api.model
    def _default_company_id(self):
        if self.env.context.get('install_mode'):
            return False
        return self.env.company

    @api.model_create_multi
    def create(self, vals_list):
        # Module XML (install_mode) keeps Odoo shared records without company,
        # e.g. Tips, Gift Card and system categories used by every tenant.
        if not self.env.context.get('install_mode'):
            for vals in vals_list:
                if not vals.get('company_id'):
                    vals['company_id'] = self.env.company.id
        return super().create(vals_list)
