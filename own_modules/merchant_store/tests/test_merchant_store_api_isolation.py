# Part of Odoo. See LICENSE file for full copyright and licensing details.

import datetime as dt
import json
import uuid

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests.common import HttpCase, get_db_name, tagged

_PII_NAME = "Cliente aislamiento"
_PII_PHONE = "555-ISO-111"
_PII_EMAIL = "aislamiento@example.com"
_PII_STREET = "Calle aislamiento 9"


@tagged("post_install", "-at_install")
class TestMerchantStoreApiIsolation(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Isolation Co A",
                "order_bridge_slug": "api-isolation-co-a",
            },
        )
        cls.company_b = Company.create(
            {
                "name": "API Isolation Co B",
                "order_bridge_slug": "api-isolation-co-b",
            },
        )
        cls._enable_merchant_store_app(cls.company_a)
        cls._enable_merchant_store_app(cls.company_b)
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        group_user = cls.env.ref("merchant_store.group_merchant_store_user")
        group_manager = cls.env.ref("merchant_store.group_merchant_store_manager")
        group_base = cls.env.ref("base.group_user")
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        cls.staff_a = Users.create(
            {
                "name": "API Isolation Staff A",
                "login": "api_isolation_staff_a",
                "password": "api_isolation_staff_a",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([group_base.id, group_user.id])],
            },
        )
        cls.staff_manager_a = Users.create(
            {
                "name": "API Isolation Manager A",
                "login": "api_isolation_manager_a",
                "password": "api_isolation_manager_a",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([group_base.id, group_manager.id])],
            },
        )
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_a = Merchant.create(
            {
                "name": "API Isolation Merchant A",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_a2 = Merchant.create(
            {
                "name": "API Isolation Merchant A2",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_b = Merchant.create(
            {
                "name": "API Isolation Merchant B",
                "company_id": cls.company_b.id,
            },
        )
        cls.api_password = "responsable_isolation_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Isolation A",
                "login": "responsable_isolation_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [Command.set([cls.merchant_a.id])],
            },
        )
        cls.product_a = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto aislamiento A",
                    "list_price": 11.0,
                    "merchant_id": cls.merchant_a.id,
                    "sale_ok": True,
                },
            )
        )
        cls.product_b = (
            cls.env["product.template"]
            .with_company(cls.company_b)
            .create(
                {
                    "name": "Producto aislamiento B",
                    "list_price": 15.0,
                    "merchant_id": cls.merchant_b.id,
                    "sale_ok": True,
                },
            )
        )
        cls.own_product = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto propio aislamiento",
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
        cls.order_a = cls._create_merchant_order(
            cls.company_a,
            cls.merchant_a,
            cls.product_a,
            cls.partner,
        )
        partner_b = cls.env["res.partner"].create(
            {
                "name": "Cliente compañía B",
                "company_id": cls.company_b.id,
            },
        )
        cls.order_b = cls._create_merchant_order(
            cls.company_b,
            cls.merchant_b,
            cls.product_b,
            partner_b,
        )
        snapshot = (
            cls.env["order_bridge.order_address_snapshot"]
            .sudo()
            .create(
                {
                    "sale_order_id": cls.order_a.id,
                    "street": _PII_STREET,
                    "phone": _PII_PHONE,
                    "state": "CU",
                    "latitude": 23.1,
                    "longitude": -82.3,
                },
            )
        )
        cls.order_a.sudo().write({"order_bridge_snapshot_address_id": snapshot.id})
        cls.snapshot = snapshot
        municipality = (
            cls.env["order_bridge.municipality"]
            .sudo()
            .create(
                {
                    "name": "Municipio aislamiento",
                    "company_id": cls.company_a.id,
                },
            )
        )
        neighborhood = (
            cls.env["order_bridge.neighborhood"]
            .sudo()
            .create(
                {
                    "name": "Barrio aislamiento",
                    "municipality_id": municipality.id,
                },
            )
        )
        cls.messaging_price = (
            cls.env["merchant_store.messaging_price"]
            .sudo()
            .create(
                {
                    "merchant_id": cls.merchant_a.id,
                    "neighborhood_id": neighborhood.id,
                    "price": 4.0,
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

    @classmethod
    def _create_merchant_order(cls, company, merchant, product, partner):
        return (
            cls.env["sale.order"]
            .with_company(company)
            .create(
                {
                    "partner_id": partner.id,
                    "merchant_id": merchant.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": product.product_variant_id.id,
                                "product_uom_qty": 1.0,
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

    def _headers(self, token, extra=None):
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        if extra:
            headers.update(extra)
        return headers

    def _token(self):
        return self._login(self.api_user.login, self.api_password)

    def _jsonrpc_authenticate(self, password):
        res = self.url_open(
            "/jsonrpc",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "method": "call",
                    "params": {
                        "service": "common",
                        "method": "authenticate",
                        "args": [get_db_name(), self.api_user.login, password, {}],
                    },
                },
            ),
            headers={"Content-Type": "application/json"},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        payload = res.json()
        return payload.get("result")

    def _issue_staff_key(self, scope):
        expires = fields.Datetime.now() + dt.timedelta(days=1)
        return self.env(user=self.staff_a.id, su=True)["res.users.apikeys"]._generate(
            scope,
            "isolation staff key",
            expires,
        )

    def test_other_company_resources_are_404_and_slug_does_not_switch_company(self):
        token = self._token()
        headers = self._headers(token)

        listed = self.url_open(
            "/api/merchant_store/admin/products",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_ids = {item["id"] for item in listed.json()["items"]}
        self.assertIn(self.product_a.id, listed_ids)
        self.assertNotIn(self.product_b.id, listed_ids)
        self.assertEqual(listed.json()["merchant_id"], self.merchant_a.id)

        foreign_merchant = self.url_open(
            f"/api/merchant_store/admin/products?merchant_id={self.merchant_b.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign_merchant.status_code, 404, foreign_merchant.text)

        foreign_product = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_b.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign_product.status_code, 404, foreign_product.text)

        foreign_variants = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_b.id}/variants",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign_variants.status_code, 404, foreign_variants.text)

        listed_orders = self.url_open(
            "/api/merchant_store/admin/orders",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed_orders.status_code, 200, listed_orders.text)
        order_ids = {item["id"] for item in listed_orders.json()["items"]}
        self.assertIn(self.order_a.id, order_ids)
        self.assertNotIn(self.order_b.id, order_ids)

        foreign_order_list = self.url_open(
            f"/api/merchant_store/admin/orders?merchant_id={self.merchant_b.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign_order_list.status_code, 404, foreign_order_list.text)

        foreign_order = self.url_open(
            f"/api/merchant_store/admin/orders/{self.order_b.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign_order.status_code, 404, foreign_order.text)

        slug_only = self.url_open(
            "/api/merchant_store/admin/products",
            headers={"X-Company-Slug": self.company_b.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(slug_only.status_code, 401, slug_only.text)

        slug_with_token = self.url_open(
            "/api/merchant_store/admin/products",
            headers=self._headers(
                token,
                {"X-Company-Slug": self.company_b.order_bridge_slug},
            ),
            timeout=60,
        )
        self.assertEqual(slug_with_token.status_code, 200, slug_with_token.text)
        self.assertEqual(slug_with_token.json()["merchant_id"], self.merchant_a.id)
        slug_ids = {item["id"] for item in slug_with_token.json()["items"]}
        self.assertIn(self.product_a.id, slug_ids)
        self.assertNotIn(self.product_b.id, slug_ids)

    def test_api_user_orm_cannot_read_pii_or_write_restricted_models(self):
        api_user = self.api_user
        company = self.company_a

        visible_orders = (
            self.env["sale.order"].with_user(api_user).with_company(company).search([])
        )
        self.assertIn(self.order_a, visible_orders)
        self.assertNotIn(self.order_b, visible_orders)

        with self.assertRaises(AccessError):
            self.partner.with_user(api_user).with_company(company).read(
                ["name", "phone", "email", "street"],
            )
        with self.assertRaises(AccessError):
            self.snapshot.with_user(api_user).with_company(company).read(
                ["street", "phone", "latitude", "longitude"],
            )

        users = (
            self.env["res.users"].with_user(api_user).with_company(company).search([])
        )
        self.assertEqual(users, api_user)
        with self.assertRaises(AccessError):
            self.staff_a.with_user(api_user).with_company(company).read(["name"])

        merchants = (
            self.env["merchant_store.merchant"]
            .with_user(api_user)
            .with_company(company)
            .search([])
        )
        self.assertEqual(merchants, self.merchant_a)
        with self.assertRaises(AccessError):
            self.merchant_a2.with_user(api_user).with_company(company).read(["name"])
        with self.assertRaises(AccessError):
            self.merchant_a.with_user(api_user).with_company(company).write(
                {"name": "Comercio hackeado"},
            )
        with self.assertRaises(AccessError):
            self.order_a.with_user(api_user).with_company(company).write(
                {"client_order_ref": "hack"},
            )
        with self.assertRaises(AccessError):
            (
                self.env["merchant_store.messaging_price"]
                .with_user(api_user)
                .with_company(company)
                .search([])
            )
        with self.assertRaises(AccessError):
            self.messaging_price.with_user(api_user).with_company(company).write(
                {"price": 1.0},
            )

        detail = self.url_open(
            f"/api/merchant_store/admin/orders/{self.order_a.id}",
            headers=self._headers(self._token()),
            timeout=60,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertNotIn(_PII_NAME, detail.text)
        self.assertNotIn(_PII_PHONE, detail.text)
        self.assertNotIn(_PII_EMAIL, detail.text)
        self.assertNotIn(_PII_STREET, detail.text)

    def test_jsonrpc_staff_keys_and_client_routes_are_closed(self):
        token = self._token()
        self.assertFalse(self._jsonrpc_authenticate(self.api_password))
        self.assertFalse(self._jsonrpc_authenticate(token))

        rpc_key = self._issue_staff_key("rpc")
        global_key = self._issue_staff_key(None)
        for key in (rpc_key, global_key):
            admin = self.url_open(
                "/api/merchant_store/admin/products",
                headers={"Authorization": f"Bearer {key}"},
                timeout=60,
            )
            self.assertEqual(admin.status_code, 401, admin.text)

        client_orders = self.url_open(
            "/api/merchant_store/orders",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
        self.assertEqual(client_orders.status_code, 401, client_orders.text)

        checkout = self.url_open(
            "/api/merchant_store/checkouts",
            data=json.dumps(
                {
                    "client_checkout_id": str(uuid.uuid4()),
                    "lines": [
                        {
                            "product_id": self.product_a.product_variant_id.id,
                            "qty": 1,
                        },
                    ],
                },
            ),
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(checkout.status_code, 401, checkout.text)

    def test_inactive_account_cannot_login_or_reuse_key(self):
        token = self._token()
        self.api_user.sudo().write({"active": False})
        try:
            login = self.url_open(
                "/api/merchant_store/admin/login",
                data=json.dumps(
                    {
                        "login": self.api_user.login,
                        "password": self.api_password,
                    },
                ),
                headers={"Content-Type": "application/json"},
                timeout=60,
            )
            self.assertEqual(login.status_code, 401, login.text)
            self.assertEqual(login.json()["error"], "unauthorized")

            listed = self.url_open(
                "/api/merchant_store/admin/products",
                headers=self._headers(token),
                timeout=60,
            )
            self.assertEqual(listed.status_code, 401, listed.text)
        finally:
            self.api_user.sudo().write({"active": True})

    def test_staff_backend_and_client_catalog_remain_intact(self):
        staff_products = (
            self.env["product.template"]
            .with_user(self.staff_a)
            .with_company(self.company_a)
            .search([])
        )
        self.assertIn(self.product_a, staff_products)
        self.assertIn(self.own_product, staff_products)
        self.assertNotIn(self.product_b, staff_products)

        staff_orders = (
            self.env["sale.order"]
            .with_user(self.staff_manager_a)
            .with_company(self.company_a)
            .search([])
        )
        self.assertIn(self.order_a, staff_orders)
        self.assertNotIn(self.order_b, staff_orders)
        self.assertEqual(
            self.order_a.with_user(self.staff_manager_a).partner_id,
            self.partner,
        )

        catalog = self.url_open(
            f"/api/merchant_store/products?merchant_id={self.merchant_a.id}",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(catalog.status_code, 200, catalog.text)
        catalog_ids = {item["id"] for item in catalog.json()["items"]}
        self.assertIn(self.product_a.product_variant_id.id, catalog_ids)

        created = self.url_open(
            "/api/merchant_store/admin/products",
            data=json.dumps({"name": "Producto aislamiento creado"}),
            headers=self._headers(self._token()),
            timeout=60,
        )
        self.assertEqual(created.status_code, 201, created.text)
        product = self.env["product.template"].browse(created.json()["id"])
        self.assertFalse(product.order_bridge_visible)
        self.assertFalse(product.available_in_pos)

        catalog_after = self.url_open(
            f"/api/merchant_store/products?merchant_id={self.merchant_a.id}",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(catalog_after.status_code, 200, catalog_after.text)
        after_ids = {item["id"] for item in catalog_after.json()["items"]}
        self.assertIn(product.product_variant_id.id, after_ids)

        apk_catalog = self.url_open(
            "/api/order_bridge/products",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(apk_catalog.status_code, 200, apk_catalog.text)
        apk_ids = set()
        for item in apk_catalog.json()["items"]:
            apk_ids.add(item["id"])
            apk_ids.update(variant["id"] for variant in item.get("variants") or [])
        self.assertIn(self.own_product.product_variant_id.id, apk_ids)
        self.assertNotIn(self.product_a.product_variant_id.id, apk_ids)
        self.assertNotIn(product.product_variant_id.id, apk_ids)
