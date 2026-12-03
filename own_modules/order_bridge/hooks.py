# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Optional provisioning of OCA fs_attachment + fs.storage (S3) for Tienda Apk media.

Requires ``fs_attachment`` installed. When environment variables for the bucket
and credentials are set, creates or updates ``fs.storage`` code
``s3_order_bridge_banners`` with:

- ``model_xmlids`` for ``order_bridge.banner`` (OCA resolves storage via
  ``model_xmlids`` / ``field_xmlids``, not ``ir.model.storage_id``)
- ``field_xmlids`` auto-discovered per database: stored binary/Image fields with
  ``attachment=True`` (``fields.Image``, or name hints like logo/favicon/cover;
  Odoo 19: ``attachment`` is not a searchable column on ``ir.model.fields``)

Bucket name (first match wins):

- ``ORDER_BRIDGE_BANNER_S3_BUCKET`` (preferred)
- ``ODOO_S3_BUCKET`` (fallback)

S3 layout:

- **Single-tenant** (production; ``ODOO_MULTI_COMPANY_S3`` unset):
  ``directory_path = <bucket>`` — objects at bucket root.
- **Multi-company** (``ODOO_MULTI_COMPANY_S3=true``, same BD, several
  ``res.company``): ``directory_path = <bucket>/{company_id}`` — shared
  bucket, one prefix per company id (OCA substitutes ``{company_id}``).

``use_as_default_for_attachments`` stays False so regenerable assets
(JS/CSS) stay in DB/filestore.

Existing images uploaded before this setup stay in the database or
filestore until re-saved (or migrated with a custom script).
"""

from __future__ import annotations

import json
import logging
import os

from odoo import fields as odoo_fields

_logger = logging.getLogger(__name__)

MEDIA_FS_STORAGE_CODE = "s3_order_bridge_banners"
# Backward-compatible alias for scripts / docs that still use the old name.
BANNER_FS_STORAGE_CODE = MEDIA_FS_STORAGE_CODE

BANNER_MODEL_XMLID = "order_bridge.model_order_bridge_banner"


def _multi_company_s3_enabled() -> bool:
    return os.environ.get("ODOO_MULTI_COMPANY_S3", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _media_s3_bucket() -> str:
    """Preferred ``ORDER_BRIDGE_BANNER_S3_BUCKET``, else ``ODOO_S3_BUCKET``."""
    return (
        os.environ.get("ORDER_BRIDGE_BANNER_S3_BUCKET")
        or os.environ.get("ODOO_S3_BUCKET")
        or ""
    ).strip()


# Backward-compatible alias.
_banner_s3_bucket = _media_s3_bucket


def _media_directory_path(bucket: str) -> str:
    """Bucket root, or ``bucket/{company_id}`` when multi-company S3 is on."""
    if _multi_company_s3_enabled():
        return f"{bucket}/{{company_id}}"
    return bucket


# Backward-compatible alias.
_banner_directory_path = _media_directory_path


def _s3_credentials() -> tuple[str, str]:
    access_key = (os.environ.get("AWS_ACCESS_KEY_ID") or "").strip()
    secret_key = (os.environ.get("AWS_SECRET_ACCESS_KEY") or "").strip()
    return access_key, secret_key


def _s3_options(access_key: str, secret_key: str) -> dict:
    options: dict = {"key": access_key, "secret": secret_key}
    endpoint = (
        os.environ.get("ORDER_BRIDGE_BANNER_S3_ENDPOINT_URL")
        or os.environ.get("AWS_ENDPOINT_URL")
        or ""
    ).strip()
    region = (os.environ.get("AWS_DEFAULT_REGION") or "").strip()
    client_kwargs: dict = {}
    if region:
        client_kwargs["region_name"] = region
    if endpoint:
        client_kwargs["endpoint_url"] = endpoint
    if client_kwargs:
        options["client_kwargs"] = client_kwargs
    return options


# Substrings matched against ``ir.model.fields.name`` (lowercase) for user media
# stored as ``ir.attachment``. Excludes generic EDI/PDF binaries (e.g.
# ``l10n_*_attachment_file``) while covering logo, favicon, cover, etc.
_USER_MEDIA_FIELD_NAME_HINTS = (
    "image",
    "logo",
    "favicon",
    "photo",
    "picture",
    "banner",
    "avatar",
    "signature",
    "background",
    "cover",
)


def _is_user_media_attachment_field(model_field) -> bool:
    """True for Image fields or binary attachment fields that hold user media."""
    if model_field is None or not getattr(model_field, "attachment", False):
        return False
    if isinstance(model_field, odoo_fields.Image):
        return True
    name = model_field.name.lower()
    return any(hint in name for hint in _USER_MEDIA_FIELD_NAME_HINTS)


def _discover_image_attachment_field_xmlids(env) -> list[str]:
    """Return XML IDs of user-media binary fields stored as attachments.

    In Odoo 19 ``ir.model.fields`` has no searchable ``attachment`` column; the
    Binary/Image ``attachment`` flag lives on the registry field. We search all
    stored binary fields on non-transient models, then keep ``fields.Image`` and
    other attachment binaries whose name looks like user media (image, logo,
    favicon, cover, …). Excludes ``__export__`` XML IDs.
    """
    Field = env["ir.model.fields"].sudo()
    candidates = Field.search(
        [
            ("ttype", "=", "binary"),
            ("store", "=", True),
            ("model_id.transient", "=", False),
        ]
    )
    keep = Field.browse()
    for irec in candidates:
        model_name = irec.model
        if model_name not in env:
            continue
        model_field = env[model_name]._fields.get(irec.name)
        if _is_user_media_attachment_field(model_field):
            keep |= irec
    xmlids_map = keep.get_external_id()
    return sorted(
        x
        for x in xmlids_map.values()
        if x and not x.startswith("__export__")
    )


def provision_media_fs_storage(env):
    """Create/update S3 fs.storage for banners + image fields (idempotent)."""
    mod = env["ir.module.module"].sudo().search([("name", "=", "fs_attachment")], limit=1)
    if not mod or mod.state != "installed":
        _logger.info(
            "order_bridge: fs_attachment not installed; skip S3 media storage provisioning"
        )
        return

    banner_model = (
        env["ir.model"].sudo().search([("model", "=", "order_bridge.banner")], limit=1)
    )
    if not banner_model:
        _logger.info(
            "order_bridge: model order_bridge.banner not loaded; "
            "skip S3 media storage provisioning"
        )
        return

    bucket = _media_s3_bucket()
    if not bucket:
        return

    access_key, secret_key = _s3_credentials()
    if not access_key or not secret_key:
        _logger.warning(
            "order_bridge: S3 bucket set (%s) but access key/secret "
            "missing (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY); skip fs.storage provisioning",
            bucket,
        )
        return

    field_xmlids = _discover_image_attachment_field_xmlids(env)
    directory_path = _media_directory_path(bucket)
    multi_company_s3 = _multi_company_s3_enabled()
    options = _s3_options(access_key, secret_key)

    Storage = env["fs.storage"].sudo()
    vals = {
        "name": "Tienda Apk media (S3)",
        "code": MEDIA_FS_STORAGE_CODE,
        "protocol": "s3",
        "directory_path": directory_path,
        "eval_options_from_env": False,
        "options": json.dumps(options),
        "optimizes_directory_path": True,
        "autovacuum_gc": True,
        "use_as_default_for_attachments": False,
        # OCA resolves via model_xmlids / field_xmlids (not ir.model.storage_id).
        "model_xmlids": BANNER_MODEL_XMLID,
        "field_xmlids": ",".join(field_xmlids) if field_xmlids else False,
    }

    existing = Storage.search([("code", "=", MEDIA_FS_STORAGE_CODE)], limit=1)
    if existing:
        existing.write(vals)
        storage = existing
    else:
        storage = Storage.create(vals)

    _logger.info(
        "order_bridge: fs.storage %s directory_path=%s "
        "multi_company_s3=%s model_xmlids=%s field_xmlids_count=%s",
        MEDIA_FS_STORAGE_CODE,
        directory_path,
        multi_company_s3,
        BANNER_MODEL_XMLID,
        len(field_xmlids),
    )
    if field_xmlids:
        _logger.info(
            "order_bridge: S3 image field_xmlids sample=%s%s",
            ",".join(field_xmlids[:5]),
            "..." if len(field_xmlids) > 5 else "",
        )
    else:
        _logger.warning(
            "order_bridge: no image attachment fields discovered for fs.storage %s",
            MEDIA_FS_STORAGE_CODE,
        )

    return storage


# Backward-compatible alias used by docker-entrypoint / S3 scripts.
provision_banner_fs_storage = provision_media_fs_storage


def ensure_order_bridge_sequences(env):
    """Create per-company OB reference sequences when missing."""
    Sequence = env["ir.sequence"].sudo()
    for company in env["res.company"].sudo().search([]):
        if Sequence.search_count([
            ("code", "=", "order_bridge.order.ref"),
            ("company_id", "=", company.id),
        ]):
            continue
        Sequence.create({
            "name": f"Referencia Tienda Apk ({company.name})",
            "code": "order_bridge.order.ref",
            "prefix": "OB-",
            "padding": 5,
            "company_id": company.id,
        })


def _company_for_device_backfill(env):
    """Main company, else the only ``res.company``. Empty recordset if ambiguous."""
    company = env.ref("base.main_company", raise_if_not_found=False)
    if company:
        return company
    companies = env["res.company"].sudo().search([], order="id", limit=2)
    if len(companies) == 1:
        return companies
    return env["res.company"]


def backfill_order_bridge_company_ids(env):
    """Assign ``company_id`` on legacy devices (and their partners) that have none.

    After adding required ``company_id`` and the multi-company ``ir.rule``, rows
    with NULL ``company_id`` disappear from Tienda Apk → Dispositivos. Fill them
    with the main company (typical single-tenant) so pending validations stay
    visible in the backend.

    Uses SQL: Odoo 19 domain optimization strips ``company_id = False`` on
    required NOT NULL fields, so ORM ``search`` never finds legacy NULL rows.
    """
    Device = env["order_bridge.device"].sudo()
    if "company_id" not in Device._fields:
        return 0

    company = _company_for_device_backfill(env)
    if not company:
        _logger.warning(
            "order_bridge: skip company_id backfill; need base.main_company "
            "or exactly one res.company"
        )
        return 0

    Device.flush_model(["company_id"])
    env.cr.execute(
        """
        UPDATE order_bridge_device
           SET company_id = %s
         WHERE company_id IS NULL
     RETURNING id, partner_id
        """,
        [company.id],
    )
    rows = env.cr.fetchall()
    if not rows:
        _logger.info("order_bridge: no devices missing company_id")
        return 0

    partner_ids = list({partner_id for _id, partner_id in rows if partner_id})
    partner_count = 0
    if partner_ids:
        env["res.partner"].flush_model(["company_id"])
        env.cr.execute(
            """
            UPDATE res_partner
               SET company_id = %s
             WHERE id = ANY(%s)
               AND company_id IS NULL
            """,
            [company.id, partner_ids],
        )
        partner_count = env.cr.rowcount

    Device.invalidate_model(["company_id"])
    env["res.partner"].invalidate_model(["company_id"])
    _logger.info(
        "order_bridge: backfilled company_id=%s on %s device(s), %s partner(s)",
        company.id,
        len(rows),
        partner_count,
    )
    return len(rows)


def backfill_product_price_currency_ids(env) -> int:
    """Populate ``product.template.price_currency_id`` on existing templates."""
    main_company = env["res.company"].sudo()._get_main_company()
    if not main_company or not main_company.currency_id:
        return 0
    env["product.template"].flush_model(["price_currency_id", "company_id"])
    env.cr.execute(
        """
        UPDATE product_template pt
           SET price_currency_id = COALESCE(c.currency_id, %s)
          FROM (SELECT id, currency_id FROM res_company) c
         WHERE pt.company_id = c.id
           AND pt.price_currency_id IS NULL
        """,
        [main_company.currency_id.id],
    )
    updated = env.cr.rowcount
    env.cr.execute(
        """
        UPDATE product_template
           SET price_currency_id = %s
         WHERE company_id IS NULL
           AND price_currency_id IS NULL
        """,
        [main_company.currency_id.id],
    )
    updated += env.cr.rowcount
    if updated:
        env["product.template"].invalidate_model(["price_currency_id", "currency_id"])
    return updated


def post_init_hook(env):
    """Odoo 19 passes ``env`` to ``post_init_hook`` (see odoo/modules/loading.py)."""
    ensure_order_bridge_sequences(env)
    backfill_order_bridge_company_ids(env)
    backfill_product_price_currency_ids(env)
    provision_media_fs_storage(env)
