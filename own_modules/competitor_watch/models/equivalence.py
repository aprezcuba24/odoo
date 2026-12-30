# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.order_bridge.utils.margin import (
    MARGIN_HELP,
    MARKUP_HELP,
    gross_margin_percent,
    markup_percent,
)


class CompetitorWatchEquivalence(models.Model):
    _name = 'competitor_watch.equivalence'
    _description = 'Equivalencia oferta-producto'
    _order = 'id'
    _check_company_auto = True

    offer_id = fields.Many2one(
        'competitor_watch.offer',
        string='Oferta',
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
    product_id = fields.Many2one(
        'product.product',
        string='Producto propio',
        ondelete='restrict',
        index=True,
    )
    suggested_product_id = fields.Many2one(
        'product.product',
        string='Producto sugerido',
        ondelete='restrict',
        help='Producto propuesto al crear la equivalencia; no cambia al editar el producto.',
    )
    state = fields.Selection(
        selection=[
            ('suggested', 'Sugerida'),
            ('confirmed', 'Confirmada'),
            ('rejected', 'Rechazada'),
        ],
        string='Estado',
        required=True,
        default='suggested',
        index=True,
    )
    reason = fields.Selection(
        selection=[
            ('barcode', 'Código de barras'),
            ('default_code', 'Referencia interna'),
            ('name', 'Nombre'),
            ('reused', 'Reutilizada'),
            ('manual', 'Manual'),
        ],
        string='Motivo',
        required=True,
        default='manual',
    )
    own_price = fields.Float(
        string='Precio propio',
        digits=(16, 4),
        readonly=True,
        copy=False,
    )
    own_cost = fields.Float(
        string='Costo',
        digits=(16, 4),
        readonly=True,
        copy=False,
    )
    own_currency = fields.Char(
        string='Moneda propia',
        size=8,
        readonly=True,
        copy=False,
    )
    margin_percent = fields.Float(
        string='Margen bruto',
        digits=(16, 4),
        readonly=True,
        copy=False,
        help=MARGIN_HELP,
    )
    margin_percent_defined = fields.Boolean(
        string='Margen bruto definido',
        readonly=True,
        copy=False,
        default=False,
    )
    competitor_margin_percent = fields.Float(
        string='Margen bruto al precio competidor',
        digits=(16, 4),
        readonly=True,
        copy=False,
        help=MARGIN_HELP,
    )
    competitor_margin_defined = fields.Boolean(
        string='Margen bruto competidor definido',
        readonly=True,
        copy=False,
        default=False,
    )
    markup_percent = fields.Float(
        string='Recargo sobre el costo',
        digits=(16, 4),
        compute='_compute_markup_percent',
        store=True,
        readonly=True,
        copy=False,
        help=MARKUP_HELP,
    )
    markup_percent_defined = fields.Boolean(
        string='Recargo sobre el costo definido',
        compute='_compute_markup_percent',
        store=True,
        readonly=True,
        copy=False,
    )
    competitor_markup_percent = fields.Float(
        string='Recargo sobre el costo al precio competidor',
        digits=(16, 4),
        compute='_compute_markup_percent',
        store=True,
        readonly=True,
        copy=False,
        help=MARKUP_HELP,
    )
    competitor_markup_defined = fields.Boolean(
        string='Recargo competidor definido',
        compute='_compute_markup_percent',
        store=True,
        readonly=True,
        copy=False,
    )

    _equivalence_offer_uniq = models.Constraint(
        'unique(offer_id)',
        'Cada oferta solo puede tener una equivalencia.',
    )

    @api.depends(
        'state',
        'own_price',
        'own_cost',
        'own_currency',
        'offer_id.price',
        'offer_id.currency',
    )
    def _compute_markup_percent(self):
        """Markup uses frozen price, cost and competitor price so history stays visible."""
        for eq in self:
            eq.markup_percent = 0.0
            eq.markup_percent_defined = False
            eq.competitor_markup_percent = 0.0
            eq.competitor_markup_defined = False
            if eq.state != 'confirmed' or eq.own_cost <= 0:
                continue
            eq.markup_percent = markup_percent(
                eq.own_price - eq.own_cost, eq.own_cost,
            )
            eq.markup_percent_defined = True
            offer_currency = (eq.offer_id.currency or '').strip().upper()
            own_currency = (eq.own_currency or '').strip().upper()
            same_currency = bool(own_currency and offer_currency == own_currency)
            if same_currency:
                eq.competitor_markup_percent = markup_percent(
                    eq.offer_id.price - eq.own_cost, eq.own_cost,
                )
                eq.competitor_markup_defined = True

    @api.model
    def _cleared_comparison_vals(self):
        return {
            'own_price': 0.0,
            'own_cost': 0.0,
            'own_currency': False,
            'margin_percent': 0.0,
            'margin_percent_defined': False,
            'competitor_margin_percent': 0.0,
            'competitor_margin_defined': False,
        }

    @api.model
    def _compute_comparison_vals(self, product, company, offer):
        """Freeze price, cost and margins at confirmation time. Does not write the product."""
        product = product.with_company(company)
        own_price = product.lst_price
        own_cost = product.standard_price
        own_currency = (company.currency_id.name or '').strip().upper() or False
        vals = {
            'own_price': own_price,
            'own_cost': own_cost,
            'own_currency': own_currency,
            'margin_percent': 0.0,
            'margin_percent_defined': False,
            'competitor_margin_percent': 0.0,
            'competitor_margin_defined': False,
        }
        if own_cost > 0 and own_price > 0:
            vals['margin_percent'] = gross_margin_percent(
                own_price - own_cost, own_price,
            )
            vals['margin_percent_defined'] = True
        offer_currency = (offer.currency or '').strip().upper()
        same_currency = bool(own_currency and offer_currency == own_currency)
        if same_currency and own_cost > 0 and offer.price > 0:
            vals['competitor_margin_percent'] = gross_margin_percent(
                offer.price - own_cost, offer.price,
            )
            vals['competitor_margin_defined'] = True
        return vals

    @api.model
    def _eligible_product_domain(self, company):
        domain = [
            ('sale_ok', '=', True),
            ('active', '=', True),
            '|',
            ('company_id', '=', False),
            ('company_id', '=', company.id),
        ]
        if 'merchant_id' in self.env['product.template']._fields:
            domain.append(('merchant_id', '=', False))
        return domain

    @api.model
    def _is_product_eligible(self, product, company):
        if not product:
            return False
        if not product.exists():
            return False
        if not product.active or not product.sale_ok:
            return False
        if product.company_id and product.company_id != company:
            return False
        if 'merchant_id' in product._fields and product.merchant_id:
            return False
        return True

    @api.model
    def _normalize_name(self, name):
        return ' '.join((name or '').casefold().split())

    @api.model
    def _names_match(self, left, right):
        a = self._normalize_name(left)
        b = self._normalize_name(right)
        if not a or not b:
            return False
        if a == b:
            return True
        shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
        return len(shorter) >= 8 and shorter in longer

    @api.model
    def _find_reused_product(self, report, external_id):
        previous_reports = self.env['competitor_watch.report'].search([
            ('site_id', '=', report.site_id.id),
            ('company_id', '=', report.company_id.id),
            ('id', '!=', report.id),
            ('state', '=', 'done'),
        ], order='launched_at desc, id desc')
        for prev_report in previous_reports:
            prev_offer = prev_report.offer_ids.filtered(
                lambda o, ext=external_id: o.external_id == ext
            )[:1]
            if not prev_offer:
                continue
            eq = prev_offer.equivalence_id
            if eq.state == 'confirmed' and eq.product_id:
                return eq.product_id
        return self.env['product.product']

    @api.model
    def _match_offer(self, offer, eligible):
        """Return (product, reason) or (empty, False) for one offer."""
        reused = self._find_reused_product(offer.report_id, offer.external_id)
        if reused and self._is_product_eligible(reused, offer.company_id):
            return reused, 'reused'

        barcode = (offer.barcode or '').strip()
        if barcode:
            by_barcode = eligible.filtered(lambda p, b=barcode: (p.barcode or '').strip() == b)
            if len(by_barcode) == 1:
                return by_barcode, 'barcode'
            if len(by_barcode) > 1:
                return self.env['product.product'], False

            by_code = eligible.filtered(
                lambda p, b=barcode: (p.default_code or '').strip() == b
            )
            if len(by_code) == 1:
                return by_code, 'default_code'
            if len(by_code) > 1:
                return self.env['product.product'], False

        by_name = eligible.filtered(lambda p: self._names_match(offer.name, p.name))
        if len(by_name) == 1:
            return by_name, 'name'
        return self.env['product.product'], False

    @api.model
    def assign_for_report(self, report):
        """Create equivalences for offers of a done report. Does not rewrite older reports."""
        report.ensure_one()
        if report.state != 'done' or not report.offer_ids:
            return self.browse()

        eligible = self.env['product.product'].search(
            self._eligible_product_domain(report.company_id)
        )
        vals_list = []
        for offer in report.offer_ids:
            if offer.equivalence_id:
                continue
            product, reason = self._match_offer(offer, eligible)
            if not product or not reason:
                continue
            state = 'confirmed' if reason == 'reused' else 'suggested'
            vals = {
                'offer_id': offer.id,
                'company_id': offer.company_id.id,
                'product_id': product.id,
                'suggested_product_id': product.id,
                'state': state,
                'reason': reason,
            }
            if state == 'confirmed':
                vals.update(self._compute_comparison_vals(product, offer.company_id, offer))
            vals_list.append(vals)
        if not vals_list:
            return self.browse()
        equivalences = self.create(vals_list)
        for eq in equivalences:
            eq.offer_id.equivalence_id = eq.id
        return equivalences

    def write(self, vals):
        vals = dict(vals)
        if 'product_id' in vals and 'state' not in vals:
            new_product_id = vals.get('product_id') or False
            to_demote = self.filtered(
                lambda e: e.state == 'confirmed' and e.product_id.id != new_product_id
            )
            remaining = self - to_demote
            result = True
            if to_demote:
                demote_vals = dict(vals, state='suggested', **self._cleared_comparison_vals())
                result = super(CompetitorWatchEquivalence, to_demote).write(demote_vals)
            if remaining:
                result = super(CompetitorWatchEquivalence, remaining).write(vals) and result
            return result
        if vals.get('state') in ('suggested', 'rejected'):
            vals = {**vals, **self._cleared_comparison_vals()}
        return super().write(vals)

    def action_confirm(self):
        for eq in self:
            if not eq.product_id:
                raise UserError(_('Confirme solo equivalencias con un producto propio.'))
            if not self._is_product_eligible(eq.product_id, eq.company_id):
                raise UserError(
                    _('El producto «%(product)s» no es elegible para esta compañía.')
                    % {'product': eq.product_id.display_name}
                )
            if eq.state == 'confirmed':
                continue
            reason = eq.reason
            if not eq.suggested_product_id or eq.product_id != eq.suggested_product_id:
                reason = 'manual'
            freeze = self._compute_comparison_vals(eq.product_id, eq.company_id, eq.offer_id)
            eq.write({
                'state': 'confirmed',
                'reason': reason,
                **freeze,
            })
        return True

    def action_reject(self):
        self.write({'state': 'rejected'})
        return True
