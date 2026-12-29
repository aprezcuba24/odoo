# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
from datetime import date

from odoo import Command, fields
from odoo.tests.common import HttpCase, tagged

_PII_NAME = "Cliente Dashboard Secreto"
_PII_PHONE = "555-DASH-999"
_PII_EMAIL = "dashboard-secreto@example.com"
_PII_STREET = "Calle Dashboard 123"
_FORBIDDEN_KEYS = {
    "partner_id",
    "partner",
    "partner_name",
    "phone",
    "email",
    "street",
    "delivery_address",
    "gps",
    "latitude",
    "longitude",
    "partner_latitude",
    "partner_longitude",
}


@tagged("post_install", "-at_install")
class TestMerchantStoreApiDashboard(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Dashboard Co A",
                "order_bridge_slug": "api-dashboard-co-a",
            },
        )
        cls.company_a.partner_id.tz = "UTC"
        cls._enable_merchant_store_app(cls.company_a)
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_a = Merchant.create(
            {
                "name": "API Dashboard Merchant A",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_a2 = Merchant.create(
            {
                "name": "API Dashboard Merchant A2",
                "company_id": cls.company_a.id,
            },
        )
        cls.api_password = "responsable_dashboard_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Dashboard A",
                "login": "responsable_dashboard_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [Command.set([cls.merchant_a.id])],
            },
        )
        cls.api_user_multi = Users.create(
            {
                "name": "Responsable Dashboard Multi",
                "login": "responsable_dashboard_multi",
                "password": "responsable_dashboard_multi",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [
                    Command.set(
                        [
                            cls.merchant_a.id,
                            cls.merchant_a2.id,
                        ],
                    ),
                ],
            },
        )
        cls.product_a = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto dashboard A",
                    "list_price": 10.0,
                    "merchant_id": cls.merchant_a.id,
                    "sale_ok": True,
                    "taxes_id": [Command.clear()],
                },
            )
        )
        cls.product_a_inactive = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto dashboard inactivo",
                    "list_price": 8.0,
                    "merchant_id": cls.merchant_a.id,
                    "sale_ok": True,
                    "active": False,
                    "taxes_id": [Command.clear()],
                },
            )
        )
        cls.product_a2 = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto dashboard A2",
                    "list_price": 13.0,
                    "merchant_id": cls.merchant_a2.id,
                    "sale_ok": True,
                    "taxes_id": [Command.clear()],
                },
            )
        )
        cls.own_product = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto propio dashboard",
                    "list_price": 9.0,
                    "company_id": cls.company_a.id,
                    "sale_ok": True,
                    "order_bridge_visible": True,
                    "taxes_id": [Command.clear()],
                },
            )
        )
        cls.partner = cls.env["res.partner"].create(
            {
                "name": _PII_NAME,
                "phone": _PII_PHONE,
                "email": _PII_EMAIL,
                "street": _PII_STREET,
                "company_id": cls.company_a.id,
            },
        )
        cls.usd = cls._currency("USD")
        cls.pricelist_usd = cls._pricelist(cls.usd, "Dashboard USD")

        cls.period_from = date(2026, 11, 10)
        cls.period_to = date(2026, 11, 12)
        cls.order_day1 = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            2.0,
            date_order="2026-11-10 12:00:00",
        )
        cls.order_day1_negotiating = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            1.0,
            date_order="2026-11-10 18:00:00",
        )
        cls.order_day1_negotiating.action_order_bridge_negotiate()
        cls.order_canceled = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            4.0,
            date_order="2026-11-11 09:00:00",
        )
        cls.order_canceled.action_order_bridge_cancel_store()
        cls.order_usd = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            1.0,
            date_order="2026-11-12 15:00:00",
            pricelist=cls.pricelist_usd,
            price_unit=20.0,
        )
        cls.order_previous = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            1.0,
            date_order="2026-11-08 12:00:00",
        )
        cls.order_current_month = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            1.0,
        )
        cls.order_a2 = cls._create_merchant_order(
            cls.merchant_a2,
            cls.product_a2,
            3.0,
            date_order="2026-11-10 12:00:00",
        )
        cls.store_order = (
            cls.env["sale.order"]
            .with_company(cls.company_a)
            .create(
                {
                    "partner_id": cls.partner.id,
                    "company_id": cls.company_a.id,
                    "order_bridge_origin": "app",
                    "date_order": "2026-11-10 12:00:00",
                    "order_line": [
                        Command.create(
                            {
                                "product_id": cls.own_product.product_variant_id.id,
                                "product_uom_qty": 1.0,
                                "price_unit": cls.own_product.list_price,
                            },
                        ),
                    ],
                },
            )
        )

    @classmethod
    def _currency(cls, name):
        currency = (
            cls.env["res.currency"]
            .with_context(active_test=False)
            .search([("name", "=", name)], limit=1)
        )
        if not currency:
            currency = cls.env["res.currency"].create(
                {
                    "name": name,
                    "symbol": name,
                    "rounding": 0.01,
                },
            )
        currency.active = True
        return currency

    @classmethod
    def _pricelist(cls, currency, name):
        return cls.env["product.pricelist"].create(
            {
                "name": name,
                "currency_id": currency.id,
                "company_id": cls.company_a.id,
            },
        )

    @classmethod
    def _enable_merchant_store_app(cls, company):
        optional = (
            cls.env["ir.model.data"]
            .sudo()
            .search(
                [
                    ("module", "=", "company_onboarding"),
                    ("name", "=", "optional_app_merchant_store"),
                ],
                limit=1,
            )
        )
        if not optional:
            return
        app = cls.env["company.optional.app"].browse(optional.res_id)
        if app.exists() and app not in company.optional_app_ids:
            company.write({"optional_app_ids": [Command.link(app.id)]})

    def _disable_merchant_store_app(self, company):
        optional = (
            self.env["ir.model.data"]
            .sudo()
            .search(
                [
                    ("module", "=", "company_onboarding"),
                    ("name", "=", "optional_app_merchant_store"),
                ],
                limit=1,
            )
        )
        if not optional:
            self.skipTest("company_onboarding no está instalado")
        app = self.env["company.optional.app"].browse(optional.res_id)
        if app.exists() and app in company.optional_app_ids:
            company.write({"optional_app_ids": [Command.unlink(app.id)]})

    @classmethod
    def _create_merchant_order(
        cls,
        merchant,
        product,
        qty,
        date_order=None,
        pricelist=None,
        price_unit=None,
    ):
        vals = {
            "partner_id": cls.partner.id,
            "merchant_id": merchant.id,
            "order_line": [
                Command.create(
                    {
                        "product_id": product.product_variant_id.id,
                        "product_uom_qty": qty,
                        "price_unit": price_unit
                        if price_unit is not None
                        else product.list_price,
                    },
                ),
            ],
        }
        if date_order:
            vals["date_order"] = date_order
        if pricelist:
            vals["pricelist_id"] = pricelist.id
        return cls.env["sale.order"].with_company(cls.company_a).create(vals)

    def _login(self, login, password):
        res = self.url_open(
            "/api/merchant_store/admin/login",
            data=json.dumps({"login": login, "password": password}),
            headers={"Content-Type": "application/json"},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["access_token"]

    def _headers(self, token):
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _token(self):
        return self._login(self.api_user.login, self.api_password)

    def _period_query(self):
        return (
            f"date_from={self.period_from.isoformat()}"
            f"&date_to={self.period_to.isoformat()}"
        )

    def _assert_no_pii(self, response):
        text = response.text
        self.assertNotIn(_PII_NAME, text)
        self.assertNotIn(_PII_PHONE, text)
        self.assertNotIn(_PII_EMAIL, text)
        self.assertNotIn(_PII_STREET, text)
        payload = response.json()
        stack = [payload]
        while stack:
            current = stack.pop()
            if isinstance(current, dict):
                self.assertFalse(_FORBIDDEN_KEYS.intersection(current))
                stack.extend(current.values())
            elif isinstance(current, list):
                stack.extend(current)

    def test_dashboard_default_month_and_kpis(self):
        token = self._token()
        headers = self._headers(token)
        today = fields.Date.context_today(self.company_a)
        month_start = today.replace(day=1)

        summary = self.url_open(
            "/api/merchant_store/admin/dashboard",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(summary.status_code, 200, summary.text)
        payload = summary.json()
        self.assertEqual(payload["merchant_id"], self.merchant_a.id)
        self.assertEqual(payload["timezone"], "UTC")
        self.assertEqual(payload["date_from"], month_start.isoformat())
        self.assertEqual(payload["date_to"], today.isoformat())
        self.assertEqual(payload["products"]["total"], 2)
        self.assertEqual(payload["products"]["active"], 1)
        self.assertEqual(payload["products"]["inactive"], 1)
        self.assertGreaterEqual(payload["order_count"], 1)
        self.assertGreaterEqual(payload["pending_now"], 1)
        self.assertIn("reviewing", payload["orders_by_state"])
        self.assertIn("canceled", payload["orders_by_state"])
        self._assert_no_pii(summary)

        ranged = self.url_open(
            f"/api/merchant_store/admin/dashboard?{self._period_query()}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(ranged.status_code, 200, ranged.text)
        data = ranged.json()
        self.assertEqual(data["date_from"], "2026-11-10")
        self.assertEqual(data["date_to"], "2026-11-12")
        self.assertEqual(data["order_count"], 4)
        self.assertEqual(data["orders_by_state"]["reviewing"], 2)
        self.assertEqual(data["orders_by_state"]["negotiating"], 1)
        self.assertEqual(data["orders_by_state"]["canceled"], 1)
        self.assertEqual(data["orders_by_state"]["delivered"], 0)
        self.assertEqual(data["comparison"]["previous_date_from"], "2026-11-07")
        self.assertEqual(data["comparison"]["previous_date_to"], "2026-11-09")
        self.assertEqual(data["comparison"]["order_count"], 1)
        self.assertTrue(data["revenue"])
        currencies = {row["currency"] for row in data["revenue"]}
        self.assertIn(self.order_day1.currency_id.name, currencies)
        self.assertIn(self.usd.name, currencies)
        canceled_amount = self.order_canceled.amount_total_with_messaging
        revenue_total = sum(row["amount"] for row in data["revenue"])
        expected = (
            self.order_day1.amount_total_with_messaging
            + self.order_day1_negotiating.amount_total_with_messaging
            + self.order_usd.amount_total_with_messaging
        )
        self.assertAlmostEqual(revenue_total, expected, places=2)
        self.assertNotAlmostEqual(revenue_total, expected + canceled_amount, places=2)
        self.assertTrue(data["top_products"])
        top = data["top_products"][0]
        self.assertEqual(top["product_id"], self.product_a.product_variant_id.id)
        self.assertGreaterEqual(top["qty"], 4.0)
        self._assert_no_pii(ranged)

    def test_timeseries_fills_empty_days(self):
        token = self._token()
        series = self.url_open(
            f"/api/merchant_store/admin/dashboard/orders-timeseries?{self._period_query()}",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(series.status_code, 200, series.text)
        payload = series.json()
        self.assertEqual(payload["merchant_id"], self.merchant_a.id)
        self.assertEqual(len(payload["points"]), 3)
        by_day = {point["date"]: point for point in payload["points"]}
        self.assertEqual(by_day["2026-11-10"]["order_count"], 2)
        self.assertEqual(by_day["2026-11-11"]["order_count"], 1)
        self.assertEqual(by_day["2026-11-12"]["order_count"], 1)
        self.assertTrue(by_day["2026-11-10"]["revenue"])
        self.assertEqual(by_day["2026-11-11"]["revenue"], [])
        self.assertTrue(by_day["2026-11-12"]["revenue"])
        self._assert_no_pii(series)

        empty_range = self.url_open(
            "/api/merchant_store/admin/dashboard/orders-timeseries"
            "?date_from=2026-10-01&date_to=2026-10-03",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(empty_range.status_code, 200, empty_range.text)
        empty_points = empty_range.json()["points"]
        self.assertEqual(len(empty_points), 3)
        self.assertTrue(all(point["order_count"] == 0 for point in empty_points))
        self.assertTrue(all(point["revenue"] == [] for point in empty_points))

    def test_dashboard_isolation_and_merchant_id(self):
        token = self._token()
        headers = self._headers(token)
        summary = self.url_open(
            f"/api/merchant_store/admin/dashboard?{self._period_query()}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(summary.status_code, 200, summary.text)
        self.assertEqual(summary.json()["order_count"], 4)

        foreign = self.url_open(
            f"/api/merchant_store/admin/dashboard?merchant_id={self.merchant_a2.id}"
            f"&{self._period_query()}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        multi = self._login(
            self.api_user_multi.login,
            "responsable_dashboard_multi",
        )
        missing = self.url_open(
            "/api/merchant_store/admin/dashboard",
            headers=self._headers(multi),
            timeout=60,
        )
        self.assertEqual(missing.status_code, 400, missing.text)
        other = self.url_open(
            f"/api/merchant_store/admin/dashboard?merchant_id={self.merchant_a2.id}"
            f"&{self._period_query()}",
            headers=self._headers(multi),
            timeout=60,
        )
        self.assertEqual(other.status_code, 200, other.text)
        self.assertEqual(other.json()["merchant_id"], self.merchant_a2.id)
        self.assertEqual(other.json()["order_count"], 1)
        self.assertEqual(other.json()["products"]["total"], 1)

    def test_invalid_dates_are_rejected(self):
        token = self._token()
        headers = self._headers(token)
        cases = [
            "/api/merchant_store/admin/dashboard?date_from=2026-11-10",
            "/api/merchant_store/admin/dashboard?date_from=2026-11-12&date_to=2026-11-10",
            "/api/merchant_store/admin/dashboard?date_from=2026-13-01&date_to=2026-13-02",
            "/api/merchant_store/admin/dashboard?date_from=2025-01-01&date_to=2026-01-03",
            "/api/merchant_store/admin/dashboard/orders-timeseries?date_from=bad&date_to=2026-11-10",
        ]
        for url in cases:
            res = self.url_open(url, headers=headers, timeout=60)
            self.assertEqual(res.status_code, 400, res.text)

    def test_device_bearer_missing_key_and_app_off(self):
        missing = self.url_open(
            "/api/merchant_store/admin/dashboard",
            timeout=60,
        )
        self.assertEqual(missing.status_code, 401, missing.text)

        device = self.url_open(
            "/api/merchant_store/admin/dashboard/orders-timeseries",
            headers={"Authorization": f"Bearer {uuid.uuid4()}"},
            timeout=60,
        )
        self.assertEqual(device.status_code, 401, device.text)

        token = self._token()
        self._disable_merchant_store_app(self.company_a)
        try:
            res = self.url_open(
                "/api/merchant_store/admin/dashboard",
                headers=self._headers(token),
                timeout=60,
            )
            self.assertEqual(res.status_code, 404, res.text)
            self.assertEqual(res.json()["error"], "not_found")
        finally:
            self._enable_merchant_store_app(self.company_a)

    def test_pending_now_ignores_period(self):
        token = self._token()
        pending_before = self.url_open(
            "/api/merchant_store/admin/dashboard?date_from=2026-10-01&date_to=2026-10-02",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(pending_before.status_code, 200, pending_before.text)
        self.assertEqual(pending_before.json()["order_count"], 0)
        self.assertGreaterEqual(pending_before.json()["pending_now"], 1)
