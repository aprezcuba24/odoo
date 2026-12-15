# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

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
        string='Productos competencia',
        compute='_compute_offer_count',
    )
    own_product_count = fields.Integer(
        string='Productos propios',
        compute='_compute_own_product_count',
    )
    category_summary_ids = fields.One2many(
        'competitor_watch.category_summary',
        'report_id',
        string='Categorías',
    )

    @api.depends('offer_ids')
    def _compute_offer_count(self):
        for report in self:
            report.offer_count = len(report.offer_ids)

    @api.depends('company_id')
    def _compute_own_product_count(self):
        Equivalence = self.env['competitor_watch.equivalence'].sudo()
        Product = self.env['product.product'].sudo()
        for report in self:
            domain = Equivalence._eligible_product_domain(report.company_id)
            report.own_product_count = Product.search_count(domain)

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

    def action_open_own_products(self):
        self.ensure_one()
        domain = self.env['competitor_watch.equivalence']._eligible_product_domain(
            self.company_id
        )
        return {
            'type': 'ir.actions.act_window',
            'name': 'Productos propios',
            'res_model': 'product.product',
            'view_mode': 'list,form',
            'domain': domain,
            'context': {'create': False},
        }

    def _build_category_summaries(self):
        """Replace category rows for this report from its offers (snapshot)."""
        self.ensure_one()
        self.category_summary_ids.unlink()
        if self.state != 'done' or not self.offer_ids:
            return self.env['competitor_watch.category_summary']

        # Catalog reads may require rights the Competencia user lacks.
        Equivalence = self.env['competitor_watch.equivalence'].sudo()
        Product = self.env['product.product'].sudo()
        Category = self.env['product.category'].sudo()

        groups = defaultdict(lambda: {'name': '', 'count': 0})
        for offer in self.offer_ids:
            key = (offer.category_external_id or '').strip() or (
                f'name:{(offer.category_name or "").strip()}'
            )
            if key in ('', 'name:'):
                key = '__uncategorized__'
                name = 'Sin categoría'
            else:
                name = (offer.category_name or '').strip() or 'Sin nombre'
            groups[key]['name'] = name
            groups[key]['count'] += 1

        eligible = Product.search(
            Equivalence._eligible_product_domain(self.company_id)
        )
        own_by_categ = defaultdict(int)
        for product in eligible:
            if product.categ_id:
                own_by_categ[product.categ_id.id] += 1

        all_categs = Category.search([])
        vals_list = []
        for external_key, data in sorted(groups.items(), key=lambda item: item[1]['name']):
            own_categ = self._match_own_category(data['name'], all_categs, Equivalence)
            own_count = own_by_categ.get(own_categ.id, 0) if own_categ else 0
            external_id = False
            if external_key not in ('__uncategorized__',) and not external_key.startswith('name:'):
                external_id = external_key
            vals_list.append({
                'report_id': self.id,
                'company_id': self.company_id.id,
                'competitor_category_external_id': external_id,
                'competitor_category_name': data['name'],
                'competitor_count': data['count'],
                'own_categ_id': own_categ.id if own_categ else False,
                'own_count': own_count,
                'match_state': 'matched' if own_categ else 'unmatched',
            })
        if not vals_list:
            return self.env['competitor_watch.category_summary']
        return self.env['competitor_watch.category_summary'].create(vals_list)

    @api.model
    def _match_own_category(self, competitor_name, categories, equivalence_model):
        """Return a unique product.category by name similarity, or empty."""
        if not (competitor_name or '').strip() or competitor_name == 'Sin categoría':
            return self.env['product.category']
        normalized = equivalence_model._normalize_name(competitor_name)
        exact = categories.filtered(
            lambda c, n=normalized: equivalence_model._normalize_name(c.name) == n
        )
        if len(exact) == 1:
            return exact
        if len(exact) > 1:
            return self.env['product.category']
        matches = categories.filtered(
            lambda c: equivalence_model._names_match(competitor_name, c.name)
        )
        if len(matches) == 1:
            return matches
        return self.env['product.category']
