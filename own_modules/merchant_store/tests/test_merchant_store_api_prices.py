# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestMerchantStoreApiPrices(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Prices Co A",
                "order_bridge_slug": "api-prices-co-a",
            },
        )
        cls._enable_merchant_store_app(cls.company_a)
        cls.cup = (
            cls.env["res.currency"]
            .with_context(active_test=False)
            .search(
                [("name", "=", "CUP")],
                limit=1,
            )
        )
        if not cls.cup:
            cls.cup = cls.env["res.currency"].create(
                {
                    "name": "CUP",
                    "symbol": "CUP",
                    "rounding": 0.01,
                },
            )
        cls.cup.active = True
        cls.usd = (
            cls.env["res.currency"]
            .with_context(active_test=False)
            .search(
                [("name", "=", "USD")],
                limit=1,
            )
        )
        cls.usd.active = True
        cls.inactive_currency = (
            cls.env["res.currency"]
            .with_context(active_test=False)
            .search([("name", "=", "XTS")], limit=1)
        )
        if not cls.inactive_currency:
            cls.inactive_currency = cls.env["res.currency"].create(
                {
                    "name": "XTS",
                    "symbol": "XTS",
                    "rounding": 0.01,
                    "active": False,
                },
            )
        else:
            cls.inactive_currency.active = False
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_a = Merchant.create(
            {
                "name": "API Prices Merchant A",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_a2 = Merchant.create(
            {
                "name": "API Prices Merchant A2",
                "company_id": cls.company_a.id,
            },
        )
        cls.api_password = "responsable_prices_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Prices A",
                "login": "responsable_prices_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [Command.set([cls.merchant_a.id])],
            },
        )
        cls.api_user_multi = Users.create(
            {
                "name": "Responsable Prices Multi",
                "login": "responsable_prices_multi",
                "password": "responsable_prices_multi",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [
                    Command.set([cls.merchant_a.id, cls.merchant_a2.id]),
                ],
            },
        )
        cls.attr_size = cls.env["product.attribute"].create(
            {
                "name": "Talla API Prices",
                "create_variant": "always",
            },
        )
        cls.val_s = cls.env["product.attribute.value"].create(
            {
                "name": "S Prices",
                "attribute_id": cls.attr_size.id,
            },
        )
        cls.val_m = cls.env["product.attribute.value"].create(
            {
                "name": "M Prices",
                "attribute_id": cls.attr_size.id,
            },
        )
        cls.product_a = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto precios A",
                    "list_price": 15.0,
                    "merchant_id": cls.merchant_a.id,
                    "sale_ok": True,
                    "attribute_line_ids": [
                        Command.create(
                            {
                                "attribute_id": cls.attr_size.id,
                                "value_ids": [
                                    Command.set([cls.val_s.id, cls.val_m.id]),
                                ],
                            },
                        ),
                    ],
                },
            )
        )
        cls.product_a2 = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto precios A2",
                    "list_price": 18.0,
                    "merchant_id": cls.merchant_a2.id,
                    "sale_ok": True,
                    "attribute_line_ids": [
                        Command.create(
                            {
                                "attribute_id": cls.attr_size.id,
                                "value_ids": [
                                    Command.set([cls.val_s.id, cls.val_m.id]),
                                ],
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

    def test_write_price_currency_and_attribute_extras(self):
        token = self._token()
        headers = self._headers(token)

        currencies = self.url_open(
            "/api/merchant_store/admin/currencies",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(currencies.status_code, 200, currencies.text)
        currency_ids = {item["id"] for item in currencies.json()["items"]}
        self.assertIn(self.cup.id, currency_ids)
        self.assertIn(self.usd.id, currency_ids)
        self.assertNotIn(self.inactive_currency.id, currency_ids)
        for item in currencies.json()["items"]:
            self.assertIn("name", item)
            self.assertIn("symbol", item)

        created = self.url_open(
            "/api/merchant_store/admin/products",
            data=json.dumps(
                {
                    "name": "Producto precio API",
                    "list_price": 20.0,
                    "price_currency_id": self.cup.id,
                },
            ),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(created.status_code, 201, created.text)
        payload = created.json()
        self.assertEqual(payload["list_price"], 20.0)
        self.assertEqual(payload["price_currency_id"], self.cup.id)
        self.assertEqual(payload["currency"], "CUP")
        product_id = payload["id"]

        patched = self.url_open(
            f"/api/merchant_store/admin/products/{product_id}",
            data=json.dumps(
                {
                    "list_price": 25.0,
                    "price_currency_id": self.usd.id,
                },
            ),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertEqual(patched.json()["list_price"], 25.0)
        self.assertEqual(patched.json()["price_currency_id"], self.usd.id)
        self.assertEqual(patched.json()["currency"], "USD")

        assigned = self.url_open(
            f"/api/merchant_store/admin/products/{product_id}/attributes",
            data=json.dumps(
                {
                    "attribute_lines": [
                        {
                            "attribute_id": self.attr_size.id,
                            "value_ids": [self.val_s.id, self.val_m.id],
                        },
                    ],
                },
            ),
            headers=headers,
            method="PUT",
            timeout=60,
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)
        line = assigned.json()["attribute_lines"][0]
        self.assertEqual(len(line["values"]), 2)
        ptav_by_value = {row["value_id"]: row for row in line["values"]}
        self.assertEqual(set(ptav_by_value), {self.val_s.id, self.val_m.id})
        for row in line["values"]:
            self.assertIn("id", row)
            self.assertIn("price_extra", row)
            self.assertEqual(row["price_extra"], 0.0)

        extras = self.url_open(
            f"/api/merchant_store/admin/products/{product_id}/attribute-values",
            data=json.dumps(
                {
                    "attribute_values": [
                        {
                            "id": ptav_by_value[self.val_s.id]["id"],
                            "price_extra": 2.0,
                        },
                        {
                            "id": ptav_by_value[self.val_m.id]["id"],
                            "price_extra": -1.0,
                        },
                    ],
                },
            ),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(extras.status_code, 200, extras.text)
        extras_payload = extras.json()
        extras_by_value = {
            row["value_id"]: row["price_extra"]
            for row in extras_payload["attribute_lines"][0]["values"]
        }
        self.assertEqual(extras_by_value[self.val_s.id], 2.0)
        self.assertEqual(extras_by_value[self.val_m.id], -1.0)
        lst_prices = {
            frozenset(row["value_id"] for row in variant["attribute_values"]): variant[
                "lst_price"
            ]
            for variant in extras_payload["variants"]
        }
        self.assertEqual(lst_prices[frozenset([self.val_s.id])], 27.0)
        self.assertEqual(lst_prices[frozenset([self.val_m.id])], 24.0)
        extras_on_variants = {
            frozenset(row["value_id"] for row in variant["attribute_values"]): variant[
                "price_extra"
            ]
            for variant in extras_payload["variants"]
        }
        self.assertEqual(extras_on_variants[frozenset([self.val_s.id])], 2.0)
        self.assertEqual(extras_on_variants[frozenset([self.val_m.id])], -1.0)

        first_variant_id = extras_payload["variants"][0]["id"]
        variant_price = self.url_open(
            f"/api/merchant_store/admin/products/{product_id}/variants/{first_variant_id}",
            data=json.dumps({"lst_price": 99.0}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(variant_price.status_code, 400, variant_price.text)

        catalog = self.url_open(
            f"/api/merchant_store/products?merchant_id={self.merchant_a.id}"
            f"&search=Producto%20precio%20API",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(catalog.status_code, 200, catalog.text)
        catalog_items = catalog.json()["items"]
        self.assertEqual(len(catalog_items), 1)
        self.assertEqual(catalog_items[0]["currency"], "USD")
        catalog_prices = {
            variant["list_price"] for variant in catalog_items[0]["variants"]
        }
        self.assertEqual(catalog_prices, {27.0, 24.0})

    def test_multi_merchant_and_foreign_ptav_are_404(self):
        token = self._login(
            self.api_user_multi.login,
            "responsable_prices_multi",
        )
        headers = self._headers(token)
        ptav_a2 = self.product_a2.attribute_line_ids.product_template_value_ids[0]
        missing = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/attribute-values",
            data=json.dumps(
                {
                    "attribute_values": [
                        {
                            "id": self.product_a.attribute_line_ids.product_template_value_ids[
                                0
                            ].id,
                            "price_extra": 3.0,
                        },
                    ],
                },
            ),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(missing.status_code, 400, missing.text)
        self.assertEqual(missing.json()["error"], "validation")

        patched = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}/attribute-values"
            f"?merchant_id={self.merchant_a2.id}",
            data=json.dumps(
                {
                    "attribute_values": [
                        {"id": ptav_a2.id, "price_extra": 4.0},
                    ],
                },
            ),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched.status_code, 200, patched.text)

        foreign_product = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}/attribute-values"
            f"?merchant_id={self.merchant_a.id}",
            data=json.dumps(
                {
                    "attribute_values": [
                        {"id": ptav_a2.id, "price_extra": 5.0},
                    ],
                },
            ),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(foreign_product.status_code, 404, foreign_product.text)

        token_a = self._token()
        foreign_ptav = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/attribute-values",
            data=json.dumps(
                {
                    "attribute_values": [
                        {"id": ptav_a2.id, "price_extra": 6.0},
                    ],
                },
            ),
            headers=self._headers(token_a),
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(foreign_ptav.status_code, 404, foreign_ptav.text)

        other_product = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}",
            data=json.dumps({"list_price": 30.0}),
            headers=self._headers(token_a),
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(other_product.status_code, 404, other_product.text)

    def test_invalid_currency_and_negative_list_price_are_rejected(self):
        token = self._token()
        headers = self._headers(token)
        invalid_currency = self.url_open(
            "/api/merchant_store/admin/products",
            data=json.dumps(
                {
                    "name": "Producto moneda inválida",
                    "price_currency_id": 999999,
                },
            ),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(invalid_currency.status_code, 400, invalid_currency.text)
        self.assertEqual(invalid_currency.json()["error"], "validation")

        inactive_currency = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}",
            data=json.dumps({"price_currency_id": self.inactive_currency.id}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(inactive_currency.status_code, 400, inactive_currency.text)
        self.assertEqual(inactive_currency.json()["error"], "validation")

        negative = self.url_open(
            "/api/merchant_store/admin/products",
            data=json.dumps(
                {
                    "name": "Producto precio negativo",
                    "list_price": -1.0,
                },
            ),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(negative.status_code, 400, negative.text)

        patched_negative = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}",
            data=json.dumps({"list_price": -2.0}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched_negative.status_code, 400, patched_negative.text)

    def test_device_bearer_and_missing_key_are_rejected(self):
        missing = self.url_open(
            "/api/merchant_store/admin/currencies",
            timeout=60,
        )
        self.assertEqual(missing.status_code, 401, missing.text)

        device = self.url_open(
            "/api/merchant_store/admin/currencies",
            headers={"Authorization": f"Bearer {uuid.uuid4()}"},
            timeout=60,
        )
        self.assertEqual(device.status_code, 401, device.text)

    def test_prices_return_404_when_merchant_store_is_off(self):
        token = self._token()
        self._disable_merchant_store_app(self.company_a)
        try:
            res = self.url_open(
                "/api/merchant_store/admin/currencies",
                headers=self._headers(token),
                timeout=60,
            )
            self.assertEqual(res.status_code, 404, res.text)
            self.assertEqual(res.json()["error"], "not_found")
        finally:
            self._enable_merchant_store_app(self.company_a)
