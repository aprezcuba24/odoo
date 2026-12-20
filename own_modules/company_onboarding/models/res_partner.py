# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import AccessError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    @api.model
    def _order_bridge_partner_company_domain(self, company):
        """Multi-tenant: never reuse a shared (company-less) contact across stores."""
        return [('company_id', '=', company.id)]

    @api.model_create_multi
    def create(self, vals_list):
        # res.company.create builds the company partner first with
        # default_parent_id=False; stamping env.company there makes stock
        # warehouse _check_company fail (partner still belongs to main).
        stamp_company = self.env.context.get('default_parent_id') is not False
        for vals in vals_list:
            if stamp_company and not vals.get('company_id'):
                vals['company_id'] = self.env.company.id
        return super().create(vals_list)

    def write(self, vals):
        if 'company_id' in vals and not vals.get('company_id') and self:
            # Keep the contact on a company: clearing company_id would hide it
            # from the new tenant rule and abort the rest of the write.
            rest = {key: value for key, value in vals.items() if key != 'company_id'}
            res = super().write(rest) if rest else True
            for partner in self:
                owner = partner.user_ids.filtered(lambda user: not user.share)[:1]
                company = partner.company_id or owner.company_id or self.env.company
                if company:
                    super(ResPartner, partner.sudo()).write({'company_id': company.id})
            return res
        return super().write(vals)

    def check_access(self, operation):
        """System admins may touch commercial partners of companies they manage.

        Tenant company partners get ``company_id`` = that company. After
        onboarding unlinks Settings admins from the tenant, the global partner
        rule blocks those partners and the company form / Entrar save fails
        with AccessError. Allow system users through for company entity partners
        only (not every contact).
        """
        try:
            return super().check_access(operation)
        except AccessError:
            if self.env.su or not self.env.user.has_group('base.group_system'):
                raise
            if not self:
                raise
            company_partners = self.env['res.company'].sudo().search([]).partner_id
            if self <= company_partners:
                return
            raise
