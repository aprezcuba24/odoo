# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged

_PII_NAME = "Cliente PII Secreto"
_PII_PHONE = "555-PII-999"
_PII_EMAIL = "pii-secreto@example.com"
_PII_STREET = "Calle PII 123"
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
class TestMerchantStoreApiOrders(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Orders Co A",
                "order_bridge_slug": "api-orders-co-a",
            },
        )
        cls._enable_merchant_store_app(cls.company_a)
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_a = Merchant.create(
            {
                "name": "API Orders Merchant A",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_a2 = Merchant.create(
            {
                "name": "API Orders Merchant A2",
                "company_id": cls.company_a.id,
            },
        )
        cls.api_password = "responsable_orders_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Orders A",
                "login": "responsable_orders_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [Command.set([cls.merchant_a.id])],
            },
        )
        cls.api_user_multi = Users.create(
            {
                "name": "Responsable Orders Multi",
                "login": "responsable_orders_multi",
                "password": "responsable_orders_multi",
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
        cls.api_user_empty = Users.create(
            {
                "name": "Responsable Orders Empty",
                "login": "responsable_orders_empty",
                "password": "responsable_orders_empty",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
            },
        )
        cls.product_a = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto pedido A",
                    "list_price": 11.0,
                    "merchant_id": cls.merchant_a.id,
                    "sale_ok": True,
                },
            )
        )
        cls.product_a2 = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto pedido A2",
                    "list_price": 13.0,
                    "merchant_id": cls.merchant_a2.id,
                    "sale_ok": True,
                },
            )
        )
        cls.own_product = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto propio pedido",
                    "list_price": 9.0,
                    "company_id": cls.company_a.id,
                    "sale_ok": True,
                    "order_bridge_visible": True,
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
        cls.order_a = cls._create_merchant_order(cls.merchant_a, cls.product_a, 2.0)
        cls.order_a_negotiating = cls._create_merchant_order(
            cls.merchant_a,
            cls.product_a,
            1.0,
        )
        cls.order_a_negotiating.action_order_bridge_negotiate()
        cls.order_a2 = cls._create_merchant_order(cls.merchant_a2, cls.product_a2, 1.0)
        cls.store_order = (
            cls.env["sale.order"]
            .with_company(cls.company_a)
            .create(
                {
                    "partner_id": cls.partner.id,
                    "company_id": cls.company_a.id,
                    "order_bridge_origin": "app",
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
    def _create_merchant_order(cls, merchant, product, qty):
        return (
            cls.env["sale.order"]
            .with_company(cls.company_a)
            .create(
                {
                    "partner_id": cls.partner.id,
                    "merchant_id": merchant.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": product.product_variant_id.id,
                                "product_uom_qty": qty,
                                "price_unit": product.list_price,
                            },
                        ),
                    ],
                },
            )
        )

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

    def test_list_and_detail_order_without_pii(self):
        token = self._token()
        headers = self._headers(token)

        listed = self.url_open(
            "/api/merchant_store/admin/orders",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_ids = {item["id"] for item in listed.json()["items"]}
        self.assertIn(self.order_a.id, listed_ids)
        self.assertIn(self.order_a_negotiating.id, listed_ids)
        self.assertNotIn(self.order_a2.id, listed_ids)
        self.assertNotIn(self.store_order.id, listed_ids)
        self.assertEqual(listed.json()["merchant_id"], self.merchant_a.id)
        self._assert_no_pii(listed)

        detail = self.url_open(
            f"/api/merchant_store/admin/orders/{self.order_a.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        payload = detail.json()
        self.assertEqual(payload["id"], self.order_a.id)
        self.assertEqual(payload["merchant_id"], self.merchant_a.id)
        self.assertEqual(payload["merchant_name"], self.merchant_a.name)
        self.assertEqual(payload["store_state"], "reviewing")
        self.assertTrue(payload["lines"])
        line = payload["lines"][0]
        self.assertEqual(line["product_id"], self.product_a.product_variant_id.id)
        self.assertEqual(line["qty"], 2.0)
        self.assertEqual(line["price_unit"], 11.0)
        self.assertIn("amount_total", payload)
        self.assertIn("amount_untaxed", payload)
        self.assertIn("amount_tax", payload)
        self.assertIn("messaging_fee", payload)
        self.assertIn("amount_total_with_messaging", payload)
        self._assert_no_pii(detail)

    def test_store_state_filter_and_invalid_value(self):
        token = self._token()
        headers = self._headers(token)
        filtered = self.url_open(
            "/api/merchant_store/admin/orders?store_state=negotiating",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(filtered.status_code, 200, filtered.text)
        filtered_ids = {item["id"] for item in filtered.json()["items"]}
        self.assertIn(self.order_a_negotiating.id, filtered_ids)
        self.assertNotIn(self.order_a.id, filtered_ids)

        invalid = self.url_open(
            "/api/merchant_store/admin/orders?store_state=unknown",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(invalid.status_code, 400, invalid.text)

    def test_multi_merchant_requires_merchant_id(self):
        token = self._login(
            self.api_user_multi.login,
            "responsable_orders_multi",
        )
        headers = self._headers(token)
        missing = self.url_open(
            "/api/merchant_store/admin/orders",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(missing.status_code, 400, missing.text)
        self.assertEqual(missing.json()["error"], "validation")

        listed = self.url_open(
            f"/api/merchant_store/admin/orders?merchant_id={self.merchant_a2.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_ids = {item["id"] for item in listed.json()["items"]}
        self.assertIn(self.order_a2.id, listed_ids)
        self.assertNotIn(self.order_a.id, listed_ids)

        foreign = self.url_open(
            "/api/merchant_store/admin/orders?merchant_id=999999",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        other_order = self.url_open(
            f"/api/merchant_store/admin/orders/{self.order_a2.id}"
            f"?merchant_id={self.merchant_a.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(other_order.status_code, 404, other_order.text)

    def test_unassigned_account_and_foreign_order_are_404(self):
        token = self._login(
            self.api_user_empty.login,
            "responsable_orders_empty",
        )
        empty = self.url_open(
            "/api/merchant_store/admin/orders",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(empty.status_code, 404, empty.text)

        token_a = self._token()
        foreign = self.url_open(
            f"/api/merchant_store/admin/orders/{self.order_a2.id}",
            headers=self._headers(token_a),
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        store = self.url_open(
            f"/api/merchant_store/admin/orders/{self.store_order.id}",
            headers=self._headers(token_a),
            timeout=60,
        )
        self.assertEqual(store.status_code, 404, store.text)

    def test_write_methods_are_not_exposed(self):
        token = self._token()
        headers = self._headers(token)
        for method in ("POST", "PATCH", "DELETE"):
            res = self.url_open(
                f"/api/merchant_store/admin/orders/{self.order_a.id}",
                data=json.dumps({"store_state": "delivered"}),
                headers=headers,
                method=method,
                timeout=60,
            )
            self.assertIn(res.status_code, (404, 405), res.text)
            self.order_a.invalidate_recordset(["order_bridge_store_state"])
            self.assertEqual(self.order_a.order_bridge_store_state, "reviewing")

        created = self.url_open(
            "/api/merchant_store/admin/orders",
            data=json.dumps({"merchant_id": self.merchant_a.id}),
            headers=headers,
            method="POST",
            timeout=60,
        )
        self.assertIn(created.status_code, (404, 405), created.text)

    def test_device_bearer_and_missing_key_are_rejected(self):
        missing = self.url_open(
            "/api/merchant_store/admin/orders",
            timeout=60,
        )
        self.assertEqual(missing.status_code, 401, missing.text)

        device = self.url_open(
            "/api/merchant_store/admin/orders",
            headers={"Authorization": f"Bearer {uuid.uuid4()}"},
            timeout=60,
        )
        self.assertEqual(device.status_code, 401, device.text)

    def test_orders_return_404_when_merchant_store_is_off(self):
        token = self._token()
        self._disable_merchant_store_app(self.company_a)
        try:
            res = self.url_open(
                "/api/merchant_store/admin/orders",
                headers=self._headers(token),
                timeout=60,
            )
            self.assertEqual(res.status_code, 404, res.text)
            self.assertEqual(res.json()["error"], "not_found")
        finally:
            self._enable_merchant_store_app(self.company_a)
