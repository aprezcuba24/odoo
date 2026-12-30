# Part of Odoo. See LICENSE file for full copyright and licensing details.

import pytz

from odoo import api, fields, models
from odoo.tools.sql import SQL

from odoo.addons.order_bridge.utils.margin import (
    MARGIN_HELP,
    MARKUP_HELP,
    gross_margin_percent,
    markup_percent,
)


class BiProfitabilityReport(models.Model):
    _name = 'bi.profitability.report'
    _description = 'Resumen de rentabilidad'
    _auto = False
    _rec_name = 'date'
    _order = 'date desc'

    company_id = fields.Many2one('res.company', string='Compañía', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Moneda', readonly=True)
    date = fields.Date(string='Fecha', readonly=True)
    sale_amount = fields.Monetary(string='Importe de venta', readonly=True)
    product_cost_amount = fields.Monetary(string='Costo de venta', readonly=True)
    gross_profit_amount = fields.Monetary(string='Ganancia', readonly=True)
    other_cost_amount = fields.Monetary(string='Otros gastos', readonly=True)
    total_cost_amount = fields.Monetary(string='Gasto total', readonly=True)
    profit_amount = fields.Monetary(string='Utilidad', readonly=True)
    margin_pct = fields.Float(
        string='Margen bruto (%)',
        compute='_compute_margin_metrics',
        digits=(16, 2),
        aggregator='avg',
        help=MARGIN_HELP,
    )
    markup_pct = fields.Float(
        string='Recargo sobre el costo (%)',
        compute='_compute_margin_metrics',
        digits=(16, 2),
        aggregator='avg',
        help=MARKUP_HELP,
    )

    @api.depends('gross_profit_amount', 'sale_amount', 'product_cost_amount')
    def _compute_margin_metrics(self):
        for rec in self:
            rec.margin_pct = gross_margin_percent(
                rec.gross_profit_amount, rec.sale_amount, scale=100.0,
            )
            rec.markup_pct = markup_percent(
                rec.gross_profit_amount, rec.product_cost_amount, scale=100.0,
            )

    _depends = {
        'sale.order': ['state', 'company_id', 'date_order'],
        'sale.order.line': [
            'product_id',
            'product_uom_qty',
            'qty_delivered',
            'price_unit',
            'purchase_price',
            'display_type',
        ],
        'stock.move': ['sale_line_id', 'state', 'origin_returned_move_id'],
        'pos.order': ['state', 'company_id', 'date_order'],
        'pos.order.line': [
            'product_id',
            'qty',
            'price_unit',
            'price_subtotal',
            'total_cost',
        ],
        'bi.other.cost': ['date', 'amount', 'state', 'company_id'],
    }

    @property
    def _table_query(self) -> SQL:
        return SQL('%s %s', self._select(), self._from())

    def _select(self) -> SQL:
        # Keep the synthetic id inside PostgreSQL int4 (Odoo Id columns).
        # ``company_id * 1_000_000 + YYYYMMDD`` overflows once company ids pass
        # ~2127. Days since 2000-01-01 stay below 100_000 until year 2273, so
        # company ids can grow past 21_000 without colliding or overflowing.
        return SQL(
            """
                SELECT
                    (
                        (c.id * 100000)
                        + (cal.period_date::date - DATE '2000-01-01')
                    ) AS id,
                    c.id AS company_id,
                    c.currency_id AS currency_id,
                    cal.period_date AS date,
                    COALESCE(sales.sale_amount, 0) AS sale_amount,
                    COALESCE(sales.product_cost_amount, 0) AS product_cost_amount,
                    (
                        COALESCE(sales.sale_amount, 0)
                        - COALESCE(sales.product_cost_amount, 0)
                    ) AS gross_profit_amount,
                    COALESCE(costs.other_cost_amount, 0) AS other_cost_amount,
                    (
                        COALESCE(sales.product_cost_amount, 0)
                        + COALESCE(costs.other_cost_amount, 0)
                    ) AS total_cost_amount,
                    (
                        COALESCE(sales.sale_amount, 0)
                        - COALESCE(sales.product_cost_amount, 0)
                        - COALESCE(costs.other_cost_amount, 0)
                    ) AS profit_amount
            """,
        )

    def _pos_linked_sale_filter(self) -> SQL:
        if 'sale_order_line_id' in self.env['pos.order.line']._fields:
            return SQL('AND l.sale_order_line_id IS NULL')
        return SQL('')

    def _sale_order_sql_extra(self) -> SQL:
        """Extra WHERE predicates on sale_order alias ``s`` (overridable)."""
        return SQL('TRUE')

    def _report_timezone(self) -> str:
        """Timezone used to turn UTC datetimes into calendar dates."""
        tz = self.env.context.get('tz') or self.env.user.tz or 'UTC'
        if tz not in pytz.all_timezones_set:
            return 'UTC'
        return tz

    def _local_date_sql(self, datetime_sql: SQL) -> SQL:
        """Cast a UTC timestamp to a date in the current user's timezone."""
        return SQL(
            "(timezone(%s, timezone('UTC', %s)))::date",
            self._report_timezone(),
            datetime_sql,
        )

    def _from(self) -> SQL:
        return SQL(
            """
                FROM res_company c
                CROSS JOIN LATERAL generate_series(
                    date_trunc(
                        'month',
                        (
                            SELECT COALESCE(
                                (
                                    SELECT MIN(first_date)
                                    FROM (
                                        SELECT MIN(%s) AS first_date
                                        FROM sale_order s
                                        WHERE s.state = 'sale'
                                          AND s.company_id = c.id
                                          AND (%s)
                                        UNION ALL
                                        SELECT MIN(%s) AS first_date
                                        FROM pos_order o
                                        WHERE o.state IN ('paid', 'done')
                                          AND o.company_id = c.id
                                        UNION ALL
                                        SELECT MIN(oc.date) AS first_date
                                        FROM bi_other_cost oc
                                        WHERE oc.state = 'confirmed'
                                          AND oc.company_id = c.id
                                    ) dates
                                ),
                                CURRENT_DATE
                            )
                        )
                    )::date,
                    (
                        date_trunc('month', CURRENT_DATE)
                        + INTERVAL '1 month'
                        - INTERVAL '1 day'
                    )::date,
                    INTERVAL '1 day'
                ) AS cal(period_date)
                LEFT JOIN (
                    SELECT
                        company_id,
                        period_date,
                        SUM(sale_amount) AS sale_amount,
                        SUM(product_cost_amount) AS product_cost_amount
                    FROM (
                        SELECT
                            s.company_id AS company_id,
                            %s AS period_date,
                            l.price_unit * (
                                CASE
                                    WHEN l.qty_delivered > 0 THEN l.qty_delivered
                                    ELSE l.product_uom_qty
                                END
                            ) AS sale_amount,
                            l.purchase_price * (
                                CASE
                                    WHEN l.qty_delivered > 0 THEN l.qty_delivered
                                    ELSE l.product_uom_qty
                                END
                            ) AS product_cost_amount
                        FROM sale_order_line l
                        JOIN sale_order s ON s.id = l.order_id
                        WHERE s.state = 'sale'
                          AND l.display_type IS NULL
                          AND l.product_id IS NOT NULL
                          AND (%s)
                          AND NOT (
                              l.qty_delivered = 0
                              AND EXISTS (
                                  SELECT 1
                                  FROM stock_move sm
                                  WHERE sm.sale_line_id = l.id
                                    AND sm.state = 'done'
                                    AND sm.origin_returned_move_id IS NULL
                              )
                          )
                        UNION ALL
                        SELECT
                            o.company_id AS company_id,
                            %s AS period_date,
                            (SIGN(l.qty) * SIGN(l.price_unit) * ABS(l.price_subtotal)) AS sale_amount,
                            COALESCE(l.total_cost, 0) AS product_cost_amount
                        FROM pos_order_line l
                        JOIN pos_order o ON o.id = l.order_id
                        WHERE o.state IN ('paid', 'done')
                          AND l.product_id IS NOT NULL
                          %s
                    ) combined
                    GROUP BY company_id, period_date
                ) sales ON (
                    sales.company_id = c.id
                    AND sales.period_date = cal.period_date
                )
                LEFT JOIN (
                    SELECT
                        oc.company_id AS company_id,
                        oc.date AS period_date,
                        SUM(oc.amount) AS other_cost_amount
                    FROM bi_other_cost oc
                    WHERE oc.state = 'confirmed'
                    GROUP BY oc.company_id, oc.date
                ) costs ON (
                    costs.company_id = c.id
                    AND costs.period_date = cal.period_date
                )
            """,
            self._local_date_sql(SQL('s.date_order')),
            self._sale_order_sql_extra(),
            self._local_date_sql(SQL('o.date_order')),
            self._local_date_sql(SQL('s.date_order')),
            self._sale_order_sql_extra(),
            self._local_date_sql(SQL('o.date_order')),
            self._pos_linked_sale_filter(),
        )
