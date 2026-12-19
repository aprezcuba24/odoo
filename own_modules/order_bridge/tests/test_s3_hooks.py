# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Tests for order_bridge S3 media fs.storage provisioning hooks."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from odoo import fields as odoo_fields
from odoo.tests.common import HttpCase, TransactionCase, tagged

from odoo.addons.order_bridge import hooks as obhooks
from odoo.addons.order_bridge.models.fs_storage_hook import (
    COMPANY_ID_PLACEHOLDER,
    FS_STORAGE_COMPANY_CTX,
    drop_missing_local_asset_attachments,
    patch_fs_storage_get_directory_path,
)


@tagged("post_install", "-at_install")
class TestOrderBridgeS3Hooks(TransactionCase):
    def test_directory_path_single_vs_multi_company(self):
        with patch.dict(
            "os.environ",
            {"ODOO_MULTI_COMPANY_S3": ""},
            clear=False,
        ):
            self.assertEqual(obhooks._media_directory_path("my-bucket"), "my-bucket")
        with patch.dict(
            "os.environ",
            {"ODOO_MULTI_COMPANY_S3": "true"},
            clear=False,
        ):
            self.assertEqual(
                obhooks._media_directory_path("my-bucket"),
                "my-bucket/{company_id}",
            )

    def test_discover_image_attachment_field_xmlids_includes_product(self):
        xmlids = obhooks._discover_image_attachment_field_xmlids(self.env)
        self.assertIn("product.field_product_template__image_1920", xmlids)
        self.assertTrue(
            any("image_variant_1920" in x for x in xmlids),
            f"expected product variant image field in {xmlids[:20]}...",
        )
        self.assertFalse(any(x.startswith("__export__") for x in xmlids))

    def test_discover_user_media_excludes_edi_attachment_binaries(self):
        xmlids = obhooks._discover_image_attachment_field_xmlids(self.env)
        self.assertFalse(
            any("edi_attachment" in x or "attachment_file" in x for x in xmlids),
            "EDI/PDF attachment binaries must not be routed to S3",
        )

    def test_is_user_media_attachment_field_by_name_and_type(self):
        product_field = self.env["product.template"]._fields["image_1920"]
        self.assertTrue(obhooks._is_user_media_attachment_field(product_field))
        logo_like = type(
            "LogoField",
            (odoo_fields.Binary,),
            {"name": "company_logo", "attachment": True},
        )()
        self.assertTrue(obhooks._is_user_media_attachment_field(logo_like))
        edi_like = type(
            "EdiField",
            (odoo_fields.Binary,),
            {"name": "l10n_edi_attachment_file", "attachment": True},
        )()
        self.assertFalse(obhooks._is_user_media_attachment_field(edi_like))

    def _csv_parts(self, raw):
        return [item.strip() for item in (raw or "").split(",") if item.strip()]

    def _detach_media_xmlids(self, model_xmlids, field_xmlids):
        """Drop claimed xmlids from existing storages inside this transaction.

        ``model_xmlids`` / ``field_xmlids`` may belong to only one fs.storage.
        A local database can already route the banner through another code
        (for example ``Bucket S3``). Provisioning the canonical storage then
        rolls back with the test.
        """
        model_set = set(model_xmlids)
        field_set = set(field_xmlids)
        for storage in self.env["fs.storage"].sudo().search([]):
            models = self._csv_parts(storage.model_xmlids)
            fields_ids = self._csv_parts(storage.field_xmlids)
            kept_models = [item for item in models if item not in model_set]
            kept_fields = [item for item in fields_ids if item not in field_set]
            vals = {}
            if kept_models != models:
                vals["model_xmlids"] = ",".join(kept_models) or False
            if kept_fields != fields_ids:
                vals["field_xmlids"] = ",".join(kept_fields) or False
            if vals:
                storage.write(vals)

    def test_provision_media_fs_storage_sets_model_and_field_xmlids(self):
        fs_mod = self.env["ir.module.module"].sudo().search(
            [("name", "=", "fs_attachment")], limit=1
        )
        if not fs_mod or fs_mod.state != "installed":
            self.skipTest("fs_attachment not installed")

        field_xmlids = obhooks._discover_image_attachment_field_xmlids(self.env)
        self._detach_media_xmlids([obhooks.BANNER_MODEL_XMLID], field_xmlids)

        env_patch = {
            "ORDER_BRIDGE_BANNER_S3_BUCKET": "test-odoo-media-bucket",
            "AWS_ACCESS_KEY_ID": "AKIA_TEST",
            "AWS_SECRET_ACCESS_KEY": "secret_test",
            "AWS_DEFAULT_REGION": "us-east-1",
            "ODOO_MULTI_COMPANY_S3": "",
        }
        with patch.dict("os.environ", env_patch, clear=False):
            storage = obhooks.provision_media_fs_storage(self.env)

        self.assertTrue(storage)
        self.assertEqual(storage.code, obhooks.MEDIA_FS_STORAGE_CODE)
        self.assertEqual(storage.directory_path, "test-odoo-media-bucket")
        self.assertEqual(storage.model_xmlids, obhooks.BANNER_MODEL_XMLID)
        self.assertFalse(storage.use_as_default_for_attachments)
        self.assertIn(
            "product.field_product_template__image_1920",
            (storage.field_xmlids or "").split(","),
        )

    def test_provision_banner_fs_storage_alias(self):
        self.assertIs(
            obhooks.provision_banner_fs_storage,
            obhooks.provision_media_fs_storage,
        )

    def test_get_directory_path_single_tenant_unchanged(self):
        fs_mod = self.env["ir.module.module"].sudo().search(
            [("name", "=", "fs_storage")], limit=1
        )
        if not fs_mod or fs_mod.state != "installed":
            self.skipTest("fs_storage not installed")

        Storage = self.env["fs.storage"].sudo()
        storage = Storage.create(
            {
                "name": "ST test storage",
                "code": "test_order_bridge_st_path",
                "protocol": "file",
                "directory_path": "my-bucket",
            }
        )
        patch_fs_storage_get_directory_path(self.registry)
        self.assertEqual(storage.get_directory_path(), "my-bucket")
        storage.unlink()

    def test_get_directory_path_multi_company_resolves_company_id(self):
        fs_mod = self.env["ir.module.module"].sudo().search(
            [("name", "=", "fs_storage")], limit=1
        )
        if not fs_mod or fs_mod.state != "installed":
            self.skipTest("fs_storage not installed")

        Storage = self.env["fs.storage"].sudo()
        storage = Storage.create(
            {
                "name": "MC test storage",
                "code": "test_order_bridge_mc_path",
                "protocol": "file",
                "directory_path": f"my-bucket/{COMPANY_ID_PLACEHOLDER}",
            }
        )
        patch_fs_storage_get_directory_path(self.registry)
        company_id = self.env.company.id
        self.assertEqual(
            storage.get_directory_path(),
            f"my-bucket/{company_id}",
        )
        storage.unlink()

    def _skip_unless_fs_attachment(self):
        fs_mod = self.env["ir.module.module"].sudo().search(
            [("name", "=", "fs_attachment")], limit=1
        )
        if not fs_mod or fs_mod.state != "installed":
            self.skipTest("fs_attachment not installed")

    def test_directory_path_uses_context_company_over_env_company(self):
        fs_mod = self.env["ir.module.module"].sudo().search(
            [("name", "=", "fs_storage")], limit=1
        )
        if not fs_mod or fs_mod.state != "installed":
            self.skipTest("fs_storage not installed")

        company_b = self.env["res.company"].create({"name": "S3 path Co B"})
        Storage = self.env["fs.storage"].sudo()
        storage = Storage.create(
            {
                "name": "MC context path storage",
                "code": "test_order_bridge_mc_ctx_path",
                "protocol": "file",
                "directory_path": f"my-bucket/{COMPANY_ID_PLACEHOLDER}",
            }
        )
        patch_fs_storage_get_directory_path(self.registry)
        self.assertEqual(
            storage.with_context(**{FS_STORAGE_COMPANY_CTX: company_b.id}).get_directory_path(),
            f"my-bucket/{company_b.id}",
        )
        storage.unlink()
        company_b.active = False

    def test_fs_cache_does_not_mix_company_prefixes(self):
        self._skip_unless_fs_attachment()
        tmp = tempfile.mkdtemp()
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "S3 cache Co B"})
        Storage = self.env["fs.storage"].sudo()
        storage = Storage.create(
            {
                "name": "MC cache storage",
                "code": "test_order_bridge_mc_cache",
                "protocol": "file",
                "directory_path": f"{tmp}/{COMPANY_ID_PLACEHOLDER}",
            }
        )
        patch_fs_storage_get_directory_path(self.registry)
        payload = b"hello-company-a"
        attachment = (
            self.env["ir.attachment"]
            .with_company(company_a)
            .with_context(
                storage_location=storage.code,
                attachment_res_model="res.company",
                attachment_res_id=company_a.id,
            )
            .create(
                {
                    "name": "company-a.bin",
                    "raw": payload,
                    "res_model": "res.company",
                    "res_id": company_a.id,
                    "company_id": company_a.id,
                }
            )
        )
        self.assertTrue(attachment.store_fname)
        self.assertIn("://", attachment.store_fname)
        stored = Path(tmp) / str(company_a.id)
        self.assertTrue(stored.exists())
        self.assertFalse((Path(tmp) / str(company_b.id)).exists())

        # Read while env.company is the other company: must still hit company A.
        data = attachment.with_company(company_b).raw
        self.assertEqual(data, payload)

        fs_a = self.env["fs.storage"].with_company(company_a).get_fs_by_code(storage.code)
        fs_b = self.env["fs.storage"].with_company(company_b).get_fs_by_code(storage.code)
        self.assertNotEqual(
            getattr(fs_a, "path", None) or getattr(fs_a, "root_path", id(fs_a)),
            getattr(fs_b, "path", None) or getattr(fs_b, "root_path", id(fs_b)),
        )
        attachment.unlink()
        storage.unlink()
        company_b.active = False

    def test_drop_missing_local_asset_attachments(self):
        attachment = self.env["ir.attachment"].sudo().create(
            {
                "name": "stale.min.js",
                "type": "binary",
                "raw": b"console.log(1)",
                "url": "/web/assets/deadbeef/stale.min.js",
                "public": True,
                "res_model": "ir.ui.view",
                "res_id": 0,
            }
        )
        self.env.cr.execute(
            """
            UPDATE ir_attachment
               SET store_fname = %s,
                   db_datas = NULL
             WHERE id = %s
            """,
            ["ff/ee/does-not-exist-order-bridge", attachment.id],
        )
        attachment.invalidate_recordset()
        remaining = drop_missing_local_asset_attachments(attachment)
        self.assertFalse(remaining)
        self.assertFalse(attachment.exists())


@tagged("post_install", "-at_install")
class TestOrderBridgeS3PublicImages(HttpCase):
    def test_public_image_other_company_reads_company_storage_prefix(self):
        fs_mod = self.env["ir.module.module"].sudo().search(
            [("name", "=", "fs_attachment")], limit=1
        )
        if not fs_mod or fs_mod.state != "installed":
            self.skipTest("fs_attachment not installed")

        png_b64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        tmp = tempfile.mkdtemp()
        company_b = self.env["res.company"].create(
            {
                "name": "OB S3 Image Co B",
                "order_bridge_slug": "ob-s3-image-co-b",
            }
        )
        field_xmlids = [
            "product.field_product_product__image_128",
            "product.field_product_template__image_1920",
            "product.field_product_product__image_variant_1920",
            "product.field_product_template__image_128",
        ]
        field_set = set(field_xmlids)
        for existing in self.env["fs.storage"].sudo().search([]):
            kept = [
                item.strip()
                for item in (existing.field_xmlids or "").split(",")
                if item.strip() and item.strip() not in field_set
            ]
            if kept != [
                item.strip()
                for item in (existing.field_xmlids or "").split(",")
                if item.strip()
            ]:
                existing.write({"field_xmlids": ",".join(kept) or False})
        Storage = self.env["fs.storage"].sudo()
        storage = Storage.create(
            {
                "name": "MC public image storage",
                "code": "test_order_bridge_mc_public_image",
                "protocol": "file",
                "directory_path": f"{tmp}/{COMPANY_ID_PLACEHOLDER}",
                "field_xmlids": ",".join(field_xmlids),
            }
        )
        patch_fs_storage_get_directory_path(self.registry)
        try:
            tmpl = (
                self.env["product.template"]
                .with_company(company_b)
                .create(
                    {
                        "name": "Producto imagen S3 otra compañía",
                        "sale_ok": True,
                        "order_bridge_visible": True,
                        "list_price": 4.0,
                        "company_id": company_b.id,
                        "image_1920": png_b64,
                    }
                )
            )
            product = tmpl.product_variant_id
            stored = Path(tmp) / str(company_b.id)
            self.assertTrue(
                stored.exists(),
                "image should be stored under the product company prefix",
            )
            response = self.url_open(
                f"/web/image/product.product/{product.id}/image_128",
                timeout=60,
            )
            self.assertEqual(response.status_code, 200, response.text)
            disposition = response.headers.get("Content-Disposition") or ""
            self.assertNotIn("placeholder", disposition)
        finally:
            self.env.cr.execute(
                """
                UPDATE ir_attachment
                   SET fs_storage_id = NULL
                 WHERE fs_storage_id = %s
                """,
                [storage.id],
            )
            self.env["ir.attachment"].invalidate_model(["fs_storage_id"])
            storage.unlink()
            company_b.active = False

