# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class CompetitorWatchCategorySummary(models.Model):
    _name = 'competitor_watch.category_summary'
    _description = 'Resumen de categoría en corrida'
    _order = 'competitor_category_name, id'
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
    competitor_category_external_id = fields.Char(string='ID categoría externa')
    competitor_category_name = fields.Char(string='Categoría competencia', required=True)
    competitor_count = fields.Integer(string='Nº competencia', required=True, default=0)
    own_categ_id = fields.Many2one(
        'product.category',
        string='Categoría propia',
        ondelete='set null',
    )
    own_count = fields.Integer(string='Nº propios', required=True, default=0)
    match_state = fields.Selection(
        selection=[
            ('matched', 'Emparejada'),
            ('unmatched', 'Sin pareja'),
        ],
        string='Estado',
        required=True,
        default='unmatched',
    )
