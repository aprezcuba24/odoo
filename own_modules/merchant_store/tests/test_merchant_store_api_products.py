# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged

_PNG_RED = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


@tagged("post_install", "-at_install")
class TestMerchantStoreApiProducts(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Products Co A",
                "order_bridge_slug": "api-products-co-a",
            }
        )
        cls._enable_merchant_store_app(cls.company_a)
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_a = Merchant.create(
            {
                "name": "API Products Merchant A",
                "company_id": cls.company_a.id,
            }
        )
        cls.merchant_a2 = Merchant.create(
            {
                "name": "API Products Merchant A2",
                "company_id": cls.company_a.id,
            }
        )
        cls.api_password = "responsable_products_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Products A",
                "login": "responsable_products_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [Command.set([cls.merchant_a.id])],
            }
        )
        cls.api_user_multi = Users.create(
            {
                "name": "Responsable Products Multi",
                "login": "responsable_products_multi",
                "password": "responsable_products_multi",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [
                    Command.set(
                        [
                            cls.merchant_a.id,
                            cls.merchant_a2.id,
                        ]
                    )
                ],
            }
        )
        cls.api_user_empty = Users.create(
            {
                "name": "Responsable Products Empty",
                "login": "responsable_products_empty",
                "password": "responsable_products_empty",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
            }
        )
        cls.product_a = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto admin A",
                    "list_price": 11.0,
                    "merchant_id": cls.merchant_a.id,
                    "sale_ok": True,
                }
            )
        )
        cls.product_a2 = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto admin A2",
                    "list_price": 13.0,
                    "merchant_id": cls.merchant_a2.id,
                    "sale_ok": True,
                }
            )
        )
        cls.own_product = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto propio admin",
                    "list_price": 9.0,
                    "company_id": cls.company_a.id,
                    "sale_ok": True,
                    "order_bridge_visible": True,
                }
            )
        )
        cls.uom_unit = cls.env.ref("uom.product_uom_unit")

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

    def test_list_create_edit_deactivate_and_delete_product(self):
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
        self.assertNotIn(self.product_a2.id, listed_ids)
        self.assertNotIn(self.own_product.id, listed_ids)
        self.assertEqual(listed.json()["merchant_id"], self.merchant_a.id)

        created = self.url_open(
            "/api/merchant_store/admin/products",
            data=json.dumps(
                {
                    "name": "Nuevo producto API",
                    "description_sale": "Descripción API",
                    "uom_id": self.uom_unit.id,
                    "image_1920": _PNG_RED,
                }
            ),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(created.status_code, 201, created.text)
        payload = created.json()
        self.assertEqual(payload["name"], "Nuevo producto API")
        self.assertEqual(payload["merchant_id"], self.merchant_a.id)
        self.assertEqual(payload["description_sale"], "Descripción API")
        self.assertTrue(payload["active"])
        self.assertTrue(payload["image_url"])
        product = self.env["product.template"].browse(payload["id"])
        self.assertEqual(product.merchant_id, self.merchant_a)
        self.assertFalse(product.order_bridge_visible)
        self.assertFalse(product.available_in_pos)
        self.assertTrue(product.sale_ok)
        self.assertFalse(product.purchase_ok)

        patched = self.url_open(
            f"/api/merchant_store/admin/products/{payload['id']}",
            data=json.dumps({"name": "Producto API editado", "active": False}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertEqual(patched.json()["name"], "Producto API editado")
        self.assertFalse(patched.json()["active"])

        listed_inactive = self.url_open(
            "/api/merchant_store/admin/products",
            headers=headers,
            timeout=60,
        )
        inactive_ids = {item["id"] for item in listed_inactive.json()["items"]}
        self.assertIn(payload["id"], inactive_ids)

        catalog = self.url_open(
            "/api/merchant_store/products",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(catalog.status_code, 200, catalog.text)
        catalog_ids = {item["id"] for item in catalog.json()["items"]}
        self.assertNotIn(product.product_variant_id.id, catalog_ids)

        deleted = self.url_open(
            f"/api/merchant_store/admin/products/{payload['id']}",
            headers=headers,
            method="DELETE",
            timeout=60,
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(deleted.json()["deleted"])
        self.assertFalse(product.exists())

    def test_multi_merchant_requires_merchant_id(self):
        token = self._login(
            self.api_user_multi.login,
            "responsable_products_multi",
        )
        headers = self._headers(token)
        missing = self.url_open(
            "/api/merchant_store/admin/products",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(missing.status_code, 400, missing.text)
        self.assertEqual(missing.json()["error"], "validation")

        listed = self.url_open(
            f"/api/merchant_store/admin/products?merchant_id={self.merchant_a2.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_ids = {item["id"] for item in listed.json()["items"]}
        self.assertIn(self.product_a2.id, listed_ids)
        self.assertNotIn(self.product_a.id, listed_ids)

        foreign = self.url_open(
            "/api/merchant_store/admin/products?merchant_id=999999",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        other_product = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}"
            f"?merchant_id={self.merchant_a.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(other_product.status_code, 404, other_product.text)

    def test_unassigned_account_and_foreign_product_are_404(self):
        token = self._login(
            self.api_user_empty.login,
            "responsable_products_empty",
        )
        empty = self.url_open(
            "/api/merchant_store/admin/products",
            headers=self._headers(token),
            timeout=60,
        )
        self.assertEqual(empty.status_code, 404, empty.text)

        token_a = self._token()
        foreign = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}",
            headers=self._headers(token_a),
            timeout=60,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

        own = self.url_open(
            f"/api/merchant_store/admin/products/{self.own_product.id}",
            headers=self._headers(token_a),
            timeout=60,
        )
        self.assertEqual(own.status_code, 404, own.text)

    def test_delete_used_in_order_is_rejected_deactivate_works(self):
        partner = self.env["res.partner"].create(
            {
                "name": "Cliente productos API",
                "company_id": self.company_a.id,
            }
        )
        product = (
            self.env["product.template"]
            .with_company(self.company_a)
            .create(
                {
                    "name": "Producto con pedido",
                    "list_price": 7.0,
                    "merchant_id": self.merchant_a.id,
                    "sale_ok": True,
                }
            )
        )
        self.env["sale.order"].with_company(self.company_a).create(
            {
                "partner_id": partner.id,
                "merchant_id": self.merchant_a.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": product.product_variant_id.id,
                            "product_uom_qty": 1.0,
                            "price_unit": product.list_price,
                        }
                    )
                ],
            }
        )
        token = self._token()
        headers = self._headers(token)
        deleted = self.url_open(
            f"/api/merchant_store/admin/products/{product.id}",
            headers=headers,
            method="DELETE",
            timeout=60,
        )
        self.assertEqual(deleted.status_code, 400, deleted.text)
        self.assertTrue(product.exists())

        patched = self.url_open(
            f"/api/merchant_store/admin/products/{product.id}",
            data=json.dumps({"active": False}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertFalse(patched.json()["active"])
        product.invalidate_recordset(["active"])
        self.assertFalse(product.active)

    def test_uoms_and_taxes_are_readable(self):
        token = self._token()
        headers = self._headers(token)
        uoms = self.url_open(
            "/api/merchant_store/admin/uoms",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(uoms.status_code, 200, uoms.text)
        uom_ids = {item["id"] for item in uoms.json()["items"]}
        self.assertIn(self.uom_unit.id, uom_ids)

        taxes = self.url_open(
            "/api/merchant_store/admin/taxes",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(taxes.status_code, 200, taxes.text)
        self.assertIn("items", taxes.json())

    def test_device_bearer_and_missing_key_are_rejected(self):
        missing = self.url_open(
            "/api/merchant_store/admin/products",
            timeout=60,
        )
        self.assertEqual(missing.status_code, 401, missing.text)

        device = self.url_open(
            "/api/merchant_store/admin/products",
            headers={"Authorization": f"Bearer {uuid.uuid4()}"},
            timeout=60,
        )
        self.assertEqual(device.status_code, 401, device.text)

    def test_products_return_404_when_merchant_store_is_off(self):
        token = self._token()
        self._disable_merchant_store_app(self.company_a)
        try:
            res = self.url_open(
                "/api/merchant_store/admin/products",
                headers=self._headers(token),
                timeout=60,
            )
            self.assertEqual(res.status_code, 404, res.text)
            self.assertEqual(res.json()["error"], "not_found")
        finally:
            self._enable_merchant_store_app(self.company_a)
