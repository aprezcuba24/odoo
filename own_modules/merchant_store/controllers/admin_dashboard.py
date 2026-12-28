# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import date, datetime, time, timedelta

import pytz

from odoo import fields, http
from odoo.http import request

from odoo.addons.order_bridge.utils.constant import (
    DEFAULT_STORE_STATE,
    STATE_CANCELED,
    STATE_NEGOTIATING,
    STATE_READY_FOR_DELIVERY,
    STATE_REVIEWING,
    STORE_STATE_VALID_CHOICES,
)
from odoo.addons.order_bridge.utils.decorators import (
    api_json_response,
    api_validated_query,
)

from ..schemas.admin import (
    AdminDashboardComparison,
    AdminDashboardDayRevenue,
    AdminDashboardOrdersByState,
    AdminDashboardProducts,
    AdminDashboardQuery,
    AdminDashboardResponse,
    AdminDashboardRevenueChange,
    AdminDashboardRevenueRow,
    AdminDashboardTimeseriesPoint,
    AdminDashboardTimeseriesResponse,
    AdminDashboardTopProduct,
    AdminDashboardTopProductAmount,
)
from ..utils.admin import resolve_merchant_store_admin_merchant
from ..utils.decorators import api_merchant_store_admin_auth, api_merchant_store_enabled

_PENDING_STATES = (
    STATE_REVIEWING,
    STATE_NEGOTIATING,
    STATE_READY_FOR_DELIVERY,
)
_STORE_STATE_KEYS = tuple(key for key, _label in STORE_STATE_VALID_CHOICES)
_TOP_PRODUCTS_LIMIT = 5


def _company_timezone(company):
    tz_name = company.sudo().partner_id.tz or "UTC"
    if tz_name not in pytz.all_timezones_set:
        return "UTC"
    return tz_name


def _today_in_tz(tz_name):
    return datetime.now(pytz.timezone(tz_name)).date()


def _resolve_period(query, tz_name):
    if query.date_from and query.date_to:
        return query.date_from, query.date_to
    today = _today_in_tz(tz_name)
    return today.replace(day=1), today


def _previous_period(date_from, date_to):
    duration = (date_to - date_from).days + 1
    previous_to = date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=duration - 1)
    return previous_from, previous_to


def _utc_bounds(date_from, date_to, tz_name):
    tz = pytz.timezone(tz_name)
    start_local = tz.localize(datetime.combine(date_from, time.min))
    end_local = tz.localize(datetime.combine(date_to + timedelta(days=1), time.min))
    start_utc = start_local.astimezone(pytz.UTC).replace(tzinfo=None)
    end_utc = end_local.astimezone(pytz.UTC).replace(tzinfo=None)
    return start_utc, end_utc


def _period_domain(merchant, date_from, date_to, tz_name):
    start_utc, end_utc = _utc_bounds(date_from, date_to, tz_name)
    return [
        ("merchant_id", "=", merchant.id),
        ("date_order", ">=", fields.Datetime.to_string(start_utc)),
        ("date_order", "<", fields.Datetime.to_string(end_utc)),
    ]


def _pct_change(current, previous):
    if not previous:
        return None
    return round((current - previous) / previous * 100.0, 2)


def _currency_name(currency):
    return currency.name if currency else None


def _as_date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    return None


def _iter_days(date_from, date_to):
    current = date_from
    while current <= date_to:
        yield current
        current += timedelta(days=1)


def _product_counts(env, merchant, company):
    Product = (
        env["product.template"].with_context(active_test=False).with_company(company)
    )
    domain = [("merchant_id", "=", merchant.id)]
    total = Product.search_count(domain)
    active = Product.search_count([*domain, ("active", "=", True)])
    return AdminDashboardProducts(
        total=total,
        active=active,
        inactive=total - active,
    )


def _orders_by_state(Order, domain):
    counts = dict.fromkeys(_STORE_STATE_KEYS, 0)
    for store_state, count in Order._read_group(
        domain,
        groupby=["order_bridge_store_state"],
        aggregates=["__count"],
    ):
        key = store_state or DEFAULT_STORE_STATE
        if key in counts:
            counts[key] += int(count or 0)
        else:
            counts[DEFAULT_STORE_STATE] += int(count or 0)
    return AdminDashboardOrdersByState(**counts), sum(counts.values())


def _revenue_rows(Order, domain):
    rows = []
    for currency, order_count, amount in Order._read_group(
        [*domain, ("order_bridge_store_state", "!=", STATE_CANCELED)],
        groupby=["currency_id"],
        aggregates=["__count", "amount_total_with_messaging:sum"],
        order="currency_id",
    ):
        count = int(order_count or 0)
        total = float(amount or 0.0)
        rows.append(
            AdminDashboardRevenueRow(
                currency=_currency_name(currency),
                amount=total,
                order_count=count,
                average_ticket=(total / count) if count else 0.0,
            ),
        )
    return rows


def _revenue_map(rows):
    return {row.currency: row for row in rows}


def _comparison(
    Order, merchant, date_from, date_to, tz_name, current_count, current_revenue
):
    previous_from, previous_to = _previous_period(date_from, date_to)
    previous_domain = _period_domain(merchant, previous_from, previous_to, tz_name)
    _previous_states, previous_count = _orders_by_state(Order, previous_domain)
    previous_revenue = _revenue_rows(Order, previous_domain)
    previous_by_currency = _revenue_map(previous_revenue)
    current_by_currency = _revenue_map(current_revenue)
    currencies = sorted(
        {*(current_by_currency.keys()), *(previous_by_currency.keys())},
        key=lambda name: name or "",
    )
    revenue_changes = []
    for currency in currencies:
        previous_amount = (
            previous_by_currency[currency].amount
            if currency in previous_by_currency
            else 0.0
        )
        current_amount = (
            current_by_currency[currency].amount
            if currency in current_by_currency
            else 0.0
        )
        revenue_changes.append(
            AdminDashboardRevenueChange(
                currency=currency,
                amount=previous_amount,
                change_pct=_pct_change(current_amount, previous_amount),
            ),
        )
    return AdminDashboardComparison(
        previous_date_from=previous_from.isoformat(),
        previous_date_to=previous_to.isoformat(),
        order_count=previous_count,
        order_count_change_pct=_pct_change(current_count, previous_count),
        revenue=revenue_changes,
    )


def _top_products(env, merchant, company, date_from, date_to, tz_name):
    start_utc, end_utc = _utc_bounds(date_from, date_to, tz_name)
    Line = env["sale.order.line"].with_company(company)
    groups = Line._read_group(
        [
            ("order_id.merchant_id", "=", merchant.id),
            ("order_id.date_order", ">=", fields.Datetime.to_string(start_utc)),
            ("order_id.date_order", "<", fields.Datetime.to_string(end_utc)),
            ("order_id.order_bridge_store_state", "!=", STATE_CANCELED),
            ("display_type", "=", False),
            ("product_id", "!=", False),
        ],
        groupby=["product_id", "currency_id"],
        aggregates=["product_uom_qty:sum", "price_subtotal:sum"],
    )
    by_product = {}
    for product, currency, qty, amount in groups:
        if not product:
            continue
        bucket = by_product.setdefault(
            product.id,
            {"product": product, "qty": 0.0, "amounts": []},
        )
        bucket["qty"] += float(qty or 0.0)
        bucket["amounts"].append(
            AdminDashboardTopProductAmount(
                currency=_currency_name(currency),
                amount=float(amount or 0.0),
            ),
        )
    ranked = sorted(
        by_product.values(),
        key=lambda item: (-item["qty"], item["product"].id),
    )[:_TOP_PRODUCTS_LIMIT]
    Product = (
        env["product.product"].with_company(company).with_context(active_test=False)
    )
    result = []
    for item in ranked:
        product = Product.browse(item["product"].id)
        name = product.display_name or product.name or ""
        amounts = sorted(item["amounts"], key=lambda row: row.currency or "")
        result.append(
            AdminDashboardTopProduct(
                product_id=product.id,
                name=name,
                qty=item["qty"],
                amounts=amounts,
            ),
        )
    return result


def _pending_now(Order, merchant):
    return Order.search_count(
        [
            ("merchant_id", "=", merchant.id),
            ("order_bridge_store_state", "in", list(_PENDING_STATES)),
        ],
    )


def _dashboard_summary(env, merchant, company, query):
    tz_name = _company_timezone(company)
    date_from, date_to = _resolve_period(query, tz_name)
    Order = env["sale.order"].with_company(company)
    domain = _period_domain(merchant, date_from, date_to, tz_name)
    orders_by_state, order_count = _orders_by_state(Order, domain)
    revenue = _revenue_rows(Order, domain)
    return AdminDashboardResponse(
        merchant_id=merchant.id,
        timezone=tz_name,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        products=_product_counts(env, merchant, company),
        orders_by_state=orders_by_state,
        order_count=order_count,
        pending_now=_pending_now(Order, merchant),
        revenue=revenue,
        comparison=_comparison(
            Order,
            merchant,
            date_from,
            date_to,
            tz_name,
            order_count,
            revenue,
        ),
        top_products=_top_products(env, merchant, company, date_from, date_to, tz_name),
    )


def _dashboard_timeseries(env, merchant, company, query):
    tz_name = _company_timezone(company)
    date_from, date_to = _resolve_period(query, tz_name)
    Order = env["sale.order"].with_company(company).with_context(tz=tz_name)
    domain = _period_domain(merchant, date_from, date_to, tz_name)
    counts_by_day = dict.fromkeys(_iter_days(date_from, date_to), 0)
    for day_value, count in Order._read_group(
        domain,
        groupby=["date_order:day"],
        aggregates=["__count"],
    ):
        day = _as_date(day_value)
        if day in counts_by_day:
            counts_by_day[day] = int(count or 0)
    revenue_by_day = defaultdict(list)
    for day_value, currency, amount in Order._read_group(
        [*domain, ("order_bridge_store_state", "!=", STATE_CANCELED)],
        groupby=["date_order:day", "currency_id"],
        aggregates=["amount_total_with_messaging:sum"],
    ):
        day = _as_date(day_value)
        if day not in counts_by_day:
            continue
        revenue_by_day[day].append(
            AdminDashboardDayRevenue(
                currency=_currency_name(currency),
                amount=float(amount or 0.0),
            ),
        )
    points = [
        AdminDashboardTimeseriesPoint(
            date=day.isoformat(),
            order_count=counts_by_day[day],
            revenue=sorted(
                revenue_by_day.get(day, []),
                key=lambda row: row.currency or "",
            ),
        )
        for day in _iter_days(date_from, date_to)
    ]
    return AdminDashboardTimeseriesResponse(
        merchant_id=merchant.id,
        timezone=tz_name,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        points=points,
    )


class MerchantStoreAdminDashboardController(http.Controller):
    @http.route(
        "/api/merchant_store/admin/dashboard",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminDashboardQuery)
    def admin_dashboard(self, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        return api_json_response(
            _dashboard_summary(request.env, merchant, admin_user.company_id, q),
        )

    @http.route(
        "/api/merchant_store/admin/dashboard/orders-timeseries",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    @api_merchant_store_admin_auth
    @api_merchant_store_enabled
    @api_validated_query(AdminDashboardQuery)
    def admin_dashboard_timeseries(self, admin_user=None, q=None, **kwargs):
        merchant, error = resolve_merchant_store_admin_merchant(
            admin_user,
            q.merchant_id,
        )
        if error:
            return error
        return api_json_response(
            _dashboard_timeseries(request.env, merchant, admin_user.company_id, q),
        )
