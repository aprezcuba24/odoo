# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class CompetitorWatchReport(models.Model):
    _name = 'competitor_watch.report'
    _description = 'Reporte de corrida de competencia'
    _order = 'launched_at desc, id desc'
    _check_company_auto = True

    name = fields.Char(required=True)
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        ondelete='cascade',
        index=True,
    )
    site_id = fields.Many2one(
        'competitor_watch.site',
        string='Sitio',
        required=True,
        ondelete='restrict',
        index=True,
        check_company=True,
    )
    launched_at = fields.Datetime(
        string='Lanzado el',
        required=True,
        default=fields.Datetime.now,
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Usuario',
        required=True,
        default=lambda self: self.env.user,
        ondelete='restrict',
    )
    state = fields.Selection(
        selection=[
            ('done', 'Hecho'),
            ('failed', 'Fallido'),
        ],
        string='Estado',
        required=True,
        default='done',
        index=True,
    )
    error_message = fields.Text(string='Mensaje de error')
    offer_ids = fields.One2many(
        'competitor_watch.offer',
        'report_id',
        string='Ofertas',
    )
    offer_count = fields.Integer(
        string='Nº ofertas',
        compute='_compute_offer_count',
    )

    @api.depends('offer_ids')
    def _compute_offer_count(self):
        for report in self:
            report.offer_count = len(report.offer_ids)

    def action_open_offers(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Ofertas',
            'res_model': 'competitor_watch.offer',
            'view_mode': 'list,form',
            'domain': [('report_id', '=', self.id)],
            'context': {
                'default_report_id': self.id,
                'default_company_id': self.company_id.id,
                'create': False,
                'edit': False,
            },
        }
