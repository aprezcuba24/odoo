# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from urllib.parse import urlparse

from odoo import Command
from odoo.tests.common import HttpCase, tagged

_PNG_RED = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


@tagged("post_install", "-at_install")
class TestMerchantStoreApiInactiveMerchant(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Inactive Co A",
                "order_bridge_slug": "api-inactive-co-a",
            },
        )
        cls._enable_merchant_store_app(cls.company_a)
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_inactive = Merchant.create(
            {
                "name": "API Inactive Merchant",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_active = Merchant.create(
            {
                "name": "API Active Merchant",
                "company_id": cls.company_a.id,
            },
        )
        cls.merchant_other = Merchant.create(
            {
                "name": "API Other Merchant",
                "company_id": cls.company_a.id,
            },
        )
        cls.product = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto comercio inactivo",
                    "list_price": 15.0,
                    "merchant_id": cls.merchant_inactive.id,
                    "sale_ok": True,
                },
            )
        )
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Cliente comercio inactivo",
                "company_id": cls.company_a.id,
            },
        )
        cls.order = (
            cls.env["sale.order"]
            .with_company(cls.company_a)
            .create(
                {
                    "partner_id": cls.partner.id,
                    "merchant_id": cls.merchant_inactive.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": cls.product.product_variant_id.id,
                                "product_uom_qty": 1.0,
                                "price_unit": cls.product.list_price,
                            },
                        ),
                    ],
                },
            )
        )
        cls.merchant_inactive.active = False
        cls.api_password = "responsable_inactive_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Inactive A",
                "login": "responsable_inactive_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [
                    Command.set([cls.merchant_inactive.id]),
                ],
            },
        )
        cls.api_user_multi = Users.create(
            {
                "name": "Responsable Inactive Multi",
                "login": "responsable_inactive_multi",
                "password": "responsable_inactive_multi",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [
                    Command.set(
                        [
                            cls.merchant_active.id,
                            cls.merchant_inactive.id,
                        ],
                    ),
                ],
            },
        )
        cls.api_user_empty = Users.create(
            {
                "name": "Responsable Inactive Empty",
                "login": "responsable_inactive_empty",
                "password": "responsable_inactive_empty",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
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

    def _image_path(self, image_url):
        parsed = urlparse(image_url)
        path = parsed.path
        if parsed.query:
            path = f"{path}?{parsed.query}"
        return path

    def test_manage_inactive_merchant_catalog_orders_and_dashboard(self):
        token = self._token()
        headers = self._headers(token)

        listed = self.url_open(
            "/api/merchant_store/admin/products",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_ids = {item["id"] for item in listed.json()["items"]}
        self.assertIn(self.product.id, listed_ids)
        self.assertEqual(listed.json()["merchant_id"], self.merchant_inactive.id)

        created = self.url_open(
            "/api/merchant_store/admin/products",
            data=json.dumps({"name": "Nuevo en comercio inactivo"}),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["merchant_id"], self.merchant_inactive.id)

        patched = self.url_open(
            f"/api/merchant_store/admin/products/{self.product.id}",
            data=json.dumps({"name": "Producto inactivo editado"}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertEqual(patched.json()["name"], "Producto inactivo editado")

        orders = self.url_open(
            "/api/merchant_store/admin/orders",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(orders.status_code, 200, orders.text)
        order_ids = {item["id"] for item in orders.json()["items"]}
        self.assertIn(self.order.id, order_ids)

        detail = self.url_open(
            f"/api/merchant_store/admin/orders/{self.order.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["merchant_id"], self.merchant_inactive.id)

        dashboard = self.url_open(
            "/api/merchant_store/admin/dashboard",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        self.assertEqual(dashboard.json()["merchant_id"], self.merchant_inactive.id)

        catalog = self.url_open(
            f"/api/merchant_store/merchants/{self.merchant_inactive.id}",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(catalog.status_code, 404, catalog.text)

    def test_inactive_merchant_images_require_signed_url(self):
        # Keep the fixture off S3 so the signed /web/image path can be asserted
        # even when object storage credentials cannot write.
        product = self.product.with_context(storage_location="file")
        product.image_1920 = _PNG_RED
        product.image_512
        product.image_128
        product.product_variant_id.image_512
        product.product_variant_id.image_128
        product.flush_recordset()
        token = self._token()
        detail = self.url_open(
            f"/api/merchant_store/admin/products/{self.product.id}",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        image_url = detail.json()["image_url"]
        self.assertTrue(image_url)
        self.assertIn("access_token=", image_url)

        signed = self.url_open(self._image_path(image_url), timeout=60)
        self.assertEqual(signed.status_code, 200, signed.text)
        unsigned_path = urlparse(image_url).path
        unsigned = self.url_open(unsigned_path, timeout=60)
        self.assertEqual(unsigned.status_code, 200, unsigned.text)
        self.assertNotEqual(signed.content, unsigned.content)
        self.assertTrue(signed.content.startswith(b"\x89PNG"))

        variants = self.url_open(
            f"/api/merchant_store/admin/products/{self.product.id}/variants",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(variants.status_code, 200, variants.text)
        variant_url = variants.json()["items"][0]["image_url"]
        self.assertIn("access_token=", variant_url)
        signed_variant = self.url_open(self._image_path(variant_url), timeout=60)
        self.assertEqual(signed_variant.status_code, 200, signed_variant.text)

    def test_admin_merchants_lists_assigned_including_inactive(self):
        token = self._token()
        listed = self.url_open(
            "/api/merchant_store/admin/merchants",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        payload = listed.json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(
            payload["items"],
            [
                {
                    "id": self.merchant_inactive.id,
                    "name": "API Inactive Merchant",
                    "active": False,
                },
            ],
        )

        multi = self.url_open(
            "/api/merchant_store/admin/merchants",
            headers=self._headers(
                self._login(
                    self.api_user_multi.login,
                    "responsable_inactive_multi",
                ),
            ),
            timeout=60,
        )
        self.assertEqual(multi.status_code, 200, multi.text)
        multi_ids = [item["id"] for item in multi.json()["items"]]
        self.assertEqual(
            set(multi_ids),
            {self.merchant_active.id, self.merchant_inactive.id},
        )
        self.assertNotIn(self.merchant_other.id, multi_ids)

        missing_merchant = self.url_open(
            "/api/merchant_store/admin/products",
            headers=self._headers(
                self._login(
                    self.api_user_multi.login,
                    "responsable_inactive_multi",
                ),
            ),
            timeout=60,
        )
        self.assertEqual(missing_merchant.status_code, 400, missing_merchant.text)

        foreign = self.url_open(
            f"/api/merchant_store/admin/products?merchant_id={self.merchant_other.id}",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        empty = self.url_open(
            "/api/merchant_store/admin/merchants",
            headers=self._headers(
                self._login(
                    self.api_user_empty.login,
                    "responsable_inactive_empty",
                ),
            ),
            timeout=60,
        )
        self.assertEqual(empty.status_code, 200, empty.text)
        self.assertEqual(empty.json(), {"items": [], "total": 0})

        missing_key = self.url_open(
            "/api/merchant_store/admin/merchants",
            timeout=60,
        )
        self.assertEqual(missing_key.status_code, 401, missing_key.text)
