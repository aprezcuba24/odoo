# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    company_onboarding_state = fields.Selection(
        selection=[
            ('pending', 'Pendiente'),
            ('done', 'Completado'),
        ],
        string='Estado onboarding compañía',
        default='done',
        copy=False,
        help='Los usuarios nuevos vía signup quedan en pendiente hasta crear su compañía.',
    )

    def _is_company_onboarding_pending(self):
        self.ensure_one()
        return self.company_onboarding_state == 'pending'

    def _company_onboarding_sync_partner_company(self):
        """Keep the login partner on the user's company (core leaves global partners)."""
        for user in self:
            partner = user.partner_id
            if partner and user.company_id and partner.company_id != user.company_id:
                partner.sudo().write({'company_id': user.company_id.id})

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        users._company_onboarding_sync_partner_company()
        return users

    def write(self, vals):
        res = super().write(vals)
        if 'company_id' in vals:
            self._company_onboarding_sync_partner_company()
        return res

    @api.model
    def _signup_create_user(self, values):
        """Crear usuario interno pendiente de onboarding (no portal)."""
        user = super()._signup_create_user(values)
        group_user = self.env.ref('base.group_user')
        write_vals = {
            'company_onboarding_state': 'pending',
            'group_ids': [(6, 0, [group_user.id])],
            'share': False,
        }
        lang_code = self.env['res.company']._company_onboarding_lang_code()
        if lang_code:
            write_vals['lang'] = lang_code
        user.sudo().write(write_vals)
        return user
