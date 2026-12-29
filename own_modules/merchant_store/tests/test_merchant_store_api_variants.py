# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid

from odoo import Command
from odoo.tests.common import HttpCase, tagged

_PNG_BLUE = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


@tagged("post_install", "-at_install")
class TestMerchantStoreApiVariants(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.company_a = Company.create(
            {
                "name": "API Variants Co A",
                "order_bridge_slug": "api-variants-co-a",
            }
        )
        cls._enable_merchant_store_app(cls.company_a)
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.api_group = cls.env.ref("merchant_store.group_merchant_store_api")
        Merchant = cls.env["merchant_store.merchant"]
        cls.merchant_a = Merchant.create(
            {
                "name": "API Variants Merchant A",
                "company_id": cls.company_a.id,
            }
        )
        cls.merchant_a2 = Merchant.create(
            {
                "name": "API Variants Merchant A2",
                "company_id": cls.company_a.id,
            }
        )
        cls.api_password = "responsable_variants_a"
        cls.api_user = Users.create(
            {
                "name": "Responsable Variants A",
                "login": "responsable_variants_a",
                "password": cls.api_password,
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [Command.set([cls.merchant_a.id])],
            }
        )
        cls.api_user_multi = Users.create(
            {
                "name": "Responsable Variants Multi",
                "login": "responsable_variants_multi",
                "password": "responsable_variants_multi",
                "company_id": cls.company_a.id,
                "company_ids": [Command.set([cls.company_a.id])],
                "group_ids": [Command.set([cls.api_group.id])],
                "merchant_store_merchant_ids": [
                    Command.set([cls.merchant_a.id, cls.merchant_a2.id])
                ],
            }
        )
        cls.product_a = (
            cls.env["product.template"]
            .with_company(cls.company_a)
            .create(
                {
                    "name": "Producto variantes A",
                    "list_price": 15.0,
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
                    "name": "Producto variantes A2",
                    "list_price": 18.0,
                    "merchant_id": cls.merchant_a2.id,
                    "sale_ok": True,
                }
            )
        )
        cls.attr_existing = cls.env["product.attribute"].create(
            {
                "name": "Talla API Var",
                "create_variant": "always",
            }
        )
        cls.val_s = cls.env["product.attribute.value"].create(
            {
                "name": "S API",
                "attribute_id": cls.attr_existing.id,
            }
        )
        cls.val_m = cls.env["product.attribute.value"].create(
            {
                "name": "M API",
                "attribute_id": cls.attr_existing.id,
            }
        )
        cls.attr_no_variant = cls.env["product.attribute"].create(
            {
                "name": "Nota API Var",
                "create_variant": "no_variant",
            }
        )
        cls.val_note = cls.env["product.attribute.value"].create(
            {
                "name": "Texto API",
                "attribute_id": cls.attr_no_variant.id,
            }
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

    def test_list_create_attributes_assign_variants_and_image(self):
        token = self._token()
        headers = self._headers(token)

        listed = self.url_open(
            "/api/merchant_store/admin/attributes",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_ids = {item["id"] for item in listed.json()["items"]}
        self.assertIn(self.attr_existing.id, listed_ids)
        self.assertNotIn(self.attr_no_variant.id, listed_ids)
        for item in listed.json()["items"]:
            self.assertNotIn("product_tmpl_ids", item)
            self.assertNotIn("number_related_products", item)

        created_attr = self.url_open(
            "/api/merchant_store/admin/attributes",
            data=json.dumps({"name": "Color API Var", "display_type": "color"}),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(created_attr.status_code, 201, created_attr.text)
        attr_id = created_attr.json()["id"]
        attribute = self.env["product.attribute"].browse(attr_id)
        self.assertEqual(attribute.create_variant, "always")
        self.assertEqual(attribute.display_type, "color")

        created_red = self.url_open(
            f"/api/merchant_store/admin/attributes/{attr_id}/values",
            data=json.dumps({"name": "Rojo API", "html_color": "#ff0000"}),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(created_red.status_code, 201, created_red.text)
        self.assertEqual(created_red.json()["html_color"], "#ff0000")
        red_id = created_red.json()["id"]

        created_blue = self.url_open(
            f"/api/merchant_store/admin/attributes/{attr_id}/values",
            data=json.dumps({"name": "Azul API"}),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(created_blue.status_code, 201, created_blue.text)
        blue_id = created_blue.json()["id"]

        assigned = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/attributes",
            data=json.dumps(
                {
                    "attribute_lines": [
                        {"attribute_id": attr_id, "value_ids": [red_id, blue_id]},
                    ]
                }
            ),
            headers=headers,
            method="PUT",
            timeout=60,
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)
        payload = assigned.json()
        self.assertEqual(len(payload["attribute_lines"]), 1)
        self.assertEqual(payload["attribute_lines"][0]["attribute_id"], attr_id)
        self.assertEqual(len(payload["variants"]), 2)
        variant_ids = [row["id"] for row in payload["variants"]]
        self.product_a.invalidate_recordset()
        self.assertEqual(
            set(self.product_a.product_variant_ids.ids),
            set(variant_ids),
        )

        detail = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(len(detail.json()["variants"]), 2)
        self.assertEqual(len(detail.json()["attribute_lines"]), 1)

        variants = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/variants",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(variants.status_code, 200, variants.text)
        self.assertEqual(variants.json()["total"], 2)
        first_variant_id = variants.json()["items"][0]["id"]
        self.assertIn("lst_price", variants.json()["items"][0])
        self.assertIn("price_extra", variants.json()["items"][0])

        patched = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/variants/{first_variant_id}",
            data=json.dumps({"image_variant_1920": _PNG_BLUE}),
            headers=headers,
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertTrue(patched.json()["image_url"])
        variant = self.env["product.product"].browse(first_variant_id)
        self.assertTrue(variant.image_variant_1920)

        catalog = self.url_open(
            f"/api/merchant_store/products?merchant_id={self.merchant_a.id}"
            f"&search=Producto%20variantes%20A",
            headers={"X-Company-Slug": self.company_a.order_bridge_slug},
            timeout=60,
        )
        self.assertEqual(catalog.status_code, 200, catalog.text)
        catalog_items = catalog.json()["items"]
        self.assertEqual(len(catalog_items), 1)
        self.assertTrue(catalog_items[0]["has_variants"])
        self.assertEqual(
            {row["id"] for row in catalog_items[0]["variants"]},
            set(variant_ids),
        )

    def test_multi_merchant_requires_merchant_id_and_foreign_is_404(self):
        token = self._login(
            self.api_user_multi.login,
            "responsable_variants_multi",
        )
        headers = self._headers(token)
        missing = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/variants",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(missing.status_code, 400, missing.text)
        self.assertEqual(missing.json()["error"], "validation")

        listed = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}/variants"
            f"?merchant_id={self.merchant_a2.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["product_tmpl_id"], self.product_a2.id)

        foreign_product = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}/variants"
            f"?merchant_id={self.merchant_a.id}",
            headers=headers,
            timeout=60,
        )
        self.assertEqual(foreign_product.status_code, 404, foreign_product.text)

        token_a = self._token()
        other_variant = self.product_a2.product_variant_id
        foreign_variant = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/variants/{other_variant.id}",
            data=json.dumps({"image_variant_1920": _PNG_BLUE}),
            headers=self._headers(token_a),
            method="PATCH",
            timeout=60,
        )
        self.assertEqual(foreign_variant.status_code, 404, foreign_variant.text)

        own_other = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a2.id}/variants",
            headers=self._headers(token_a),
            timeout=60,
        )
        self.assertEqual(own_other.status_code, 404, own_other.text)

    def test_no_variant_attribute_and_foreign_value_are_rejected(self):
        token = self._token()
        headers = self._headers(token)
        no_variant = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/attributes",
            data=json.dumps(
                {
                    "attribute_lines": [
                        {
                            "attribute_id": self.attr_no_variant.id,
                            "value_ids": [self.val_note.id],
                        }
                    ]
                }
            ),
            headers=headers,
            method="PUT",
            timeout=60,
        )
        self.assertEqual(no_variant.status_code, 400, no_variant.text)
        self.assertEqual(no_variant.json()["error"], "validation")

        wrong_value = self.url_open(
            f"/api/merchant_store/admin/products/{self.product_a.id}/attributes",
            data=json.dumps(
                {
                    "attribute_lines": [
                        {
                            "attribute_id": self.attr_existing.id,
                            "value_ids": [self.val_note.id],
                        }
                    ]
                }
            ),
            headers=headers,
            method="PUT",
            timeout=60,
        )
        self.assertEqual(wrong_value.status_code, 400, wrong_value.text)
        self.assertEqual(wrong_value.json()["error"], "validation")

        create_on_no_variant = self.url_open(
            f"/api/merchant_store/admin/attributes/{self.attr_no_variant.id}/values",
            data=json.dumps({"name": "Otro texto"}),
            headers=headers,
            timeout=60,
        )
        self.assertEqual(
            create_on_no_variant.status_code, 404, create_on_no_variant.text
        )

    def test_device_bearer_and_missing_key_are_rejected(self):
        missing = self.url_open(
            "/api/merchant_store/admin/attributes",
            timeout=60,
        )
        self.assertEqual(missing.status_code, 401, missing.text)

        device = self.url_open(
            "/api/merchant_store/admin/attributes",
            headers={"Authorization": f"Bearer {uuid.uuid4()}"},
            timeout=60,
        )
        self.assertEqual(device.status_code, 401, device.text)

    def test_variants_return_404_when_merchant_store_is_off(self):
        token = self._token()
        self._disable_merchant_store_app(self.company_a)
        try:
            res = self.url_open(
                "/api/merchant_store/admin/attributes",
                headers=self._headers(token),
                timeout=60,
            )
            self.assertEqual(res.status_code, 404, res.text)
            self.assertEqual(res.json()["error"], "not_found")
        finally:
            self._enable_merchant_store_app(self.company_a)
