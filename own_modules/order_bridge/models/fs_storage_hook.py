# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Optional runtime patch for OCA fs.storage ``get_directory_path``.

OCA only substitutes ``{db_name}``. When ``ODOO_MULTI_COMPANY_S3`` is enabled,
``provision_media_fs_storage`` writes ``directory_path = <bucket>/{company_id}``.
This hook adds ``{company_id}`` substitution without adding ``fs.storage`` to
``depends`` (single-tenant without S3 is unchanged: no registry entry or path
without the placeholder → original OCA method).

Reads and writes use the attachment/record company, not the request
``env.company``. OCA caches one filesystem per storage code; that cache is
bypassed when the path contains ``{company_id}`` so workers can serve several
companies.
"""

from __future__ import annotations

import os

from odoo import models
from odoo.exceptions import MissingError

COMPANY_ID_PLACEHOLDER = "{company_id}"
FS_STORAGE_COMPANY_CTX = "fs_storage_company_id"


def _directory_path_has_company_placeholder(storage) -> bool:
    path = storage.directory_path
    return isinstance(path, str) and COMPANY_ID_PLACEHOLDER in path


def _company_id_from_res(env, res_model, res_id):
    if not res_model or not res_id or res_model not in env:
        return None
    try:
        record = env[res_model].sudo().browse(int(res_id)).exists()
    except (TypeError, ValueError):
        return None
    if not record or "company_id" not in record._fields:
        return None
    company = record.company_id
    return company.id if company else None


def resolve_fs_storage_company_id(records) -> int:
    """Company used for ``{company_id}`` S3 prefixes.

    Priority: explicit context → related record company → attachment
    ``company_id`` → ``env.company``.
    """
    env = records.env
    ctx_cid = env.context.get(FS_STORAGE_COMPANY_CTX)
    if ctx_cid:
        return int(ctx_cid)
    cid = _company_id_from_res(
        env,
        env.context.get("attachment_res_model"),
        env.context.get("attachment_res_id"),
    )
    if cid:
        return cid
    if getattr(records, "_name", None) == "ir.attachment" and records.ids:
        attachment = records[:1].sudo()
        cid = _company_id_from_res(env, attachment.res_model, attachment.res_id)
        if cid:
            return cid
        if attachment.company_id:
            return attachment.company_id.id
    return env.company.id


def with_fs_storage_company(records):
    company_id = resolve_fs_storage_company_id(records)
    if records.env.context.get(FS_STORAGE_COMPANY_CTX) == company_id:
        return records
    return records.with_context(**{FS_STORAGE_COMPANY_CTX: company_id})


def _company_fs_cache(pool) -> dict:
    cache = getattr(pool, "_order_bridge_fs_by_company", None)
    if cache is None:
        cache = {}
        pool._order_bridge_fs_by_company = cache
    return cache


def _filesystem_for_company(storage):
    """Return a rooted filesystem for this storage and company, without OCA's code cache."""
    storage.ensure_one()
    company_id = resolve_fs_storage_company_id(storage)
    cache = _company_fs_cache(storage.pool)
    key = (storage.id, company_id)
    filesystem = cache.get(key)
    if filesystem is None:
        filesystem = (
            storage.with_context(**{FS_STORAGE_COMPANY_CTX: company_id})
            .sudo()
            ._get_filesystem()
        )
        cache[key] = filesystem
    return filesystem


def attachment_missing_local_file(attachment) -> bool:
    """True when a filestore ``store_fname`` points at a file that is gone."""
    attachment.ensure_one()
    fname = attachment.store_fname
    if not fname or "://" in fname:
        return False
    return not os.path.exists(attachment._full_path(fname))


def drop_missing_local_asset_attachments(attachments):
    """Unlink regenerable ``/web/assets`` rows whose filestore file disappeared."""
    stale = attachments.browse()
    for attachment in attachments:
        url = attachment.url or ""
        if url.startswith("/web/assets/") and attachment_missing_local_file(attachment):
            stale |= attachment
    if stale:
        stale.sudo().unlink()
    return attachments - stale


def patch_fs_storage_get_directory_path(registry) -> None:
    """Monkey-patch ``fs.storage`` path, cache and attachment IO once per registry."""
    if "fs.storage" not in registry:
        return
    FsStorage = registry["fs.storage"]
    if getattr(FsStorage, "_order_bridge_company_id_path_patched", False):
        return

    original_get_directory_path = FsStorage.get_directory_path
    original_get_fs_by_code = FsStorage.get_fs_by_code
    original_fs = FsStorage.fs

    def get_directory_path(self):
        path = self.directory_path
        if not isinstance(path, str) or COMPANY_ID_PLACEHOLDER not in path:
            return original_get_directory_path(self)
        return path.format(
            db_name=self.env.cr.dbname,
            company_id=resolve_fs_storage_company_id(self),
        )

    def get_fs_by_code(self, code, force_no_cache=False):
        storage = self.get_by_code(code)
        if storage and _directory_path_has_company_placeholder(storage):
            return _filesystem_for_company(storage)
        return original_get_fs_by_code(self, code, force_no_cache=force_no_cache)

    def fs(self):
        if self and _directory_path_has_company_placeholder(self):
            return _filesystem_for_company(self)
        return original_fs.fget(self)

    FsStorage.get_directory_path = get_directory_path
    FsStorage.get_fs_by_code = get_fs_by_code
    FsStorage.fs = property(fs)
    FsStorage._order_bridge_company_id_path_patched = True

    _patch_ir_attachment_fs_company(registry)
    _patch_assets_bundle_missing_files()


def _patch_ir_attachment_fs_company(registry) -> None:
    if "ir.attachment" not in registry:
        return
    IrAttachment = registry["ir.attachment"]
    if getattr(IrAttachment, "_order_bridge_fs_company_patched", False):
        return

    original_file_read = IrAttachment._file_read
    original_file_write = IrAttachment._file_write
    original_open = getattr(IrAttachment, "open", None)
    original_get_fs_parts = getattr(IrAttachment, "_get_fs_parts", None)
    original_storage_file_read = getattr(IrAttachment, "_storage_file_read", None)
    original_storage_file_write = getattr(IrAttachment, "_storage_file_write", None)
    original_to_http_stream = IrAttachment._to_http_stream

    def _file_read(self, fname, size=None):
        return original_file_read(with_fs_storage_company(self), fname, size=size)

    def _file_write(self, bin_data, checksum):
        return original_file_write(with_fs_storage_company(self), bin_data, checksum)

    def _to_http_stream(self):
        self.ensure_one()
        url = self.url or ""
        if url.startswith("/web/assets/") and attachment_missing_local_file(self):
            raise MissingError(
                self.env._("The related attachment does not exist."),
            )
        return original_to_http_stream(self)

    IrAttachment._file_read = _file_read
    IrAttachment._file_write = _file_write
    IrAttachment._to_http_stream = _to_http_stream

    if original_open:

        def attachment_open(self, *args, **kwargs):
            return original_open(with_fs_storage_company(self), *args, **kwargs)

        IrAttachment.open = attachment_open

    if original_get_fs_parts:

        def _get_fs_parts(self):
            return original_get_fs_parts(with_fs_storage_company(self))

        IrAttachment._get_fs_parts = _get_fs_parts

    if original_storage_file_read:

        def _storage_file_read(self, fname, size=None):
            return original_storage_file_read(
                with_fs_storage_company(self), fname, size=size,
            )

        IrAttachment._storage_file_read = _storage_file_read

    if original_storage_file_write:

        def _storage_file_write(self, bin_data):
            return original_storage_file_write(with_fs_storage_company(self), bin_data)

        IrAttachment._storage_file_write = _storage_file_write

    IrAttachment._order_bridge_fs_company_patched = True


def _patch_assets_bundle_missing_files() -> None:
    from odoo.addons.base.models.assetsbundle import AssetsBundle

    if getattr(AssetsBundle, "_order_bridge_missing_assets_patched", False):
        return

    original_get_attachments = AssetsBundle.get_attachments

    def get_attachments(self, extension, ignore_version=False):
        attachments = original_get_attachments(
            self, extension, ignore_version=ignore_version,
        )
        return drop_missing_local_asset_attachments(attachments)

    AssetsBundle.get_attachments = get_attachments
    AssetsBundle._order_bridge_missing_assets_patched = True


class OrderBridgeFsStorageHook(models.AbstractModel):
    _name = "order_bridge.fs_storage.hook"
    _description = "Register fs.storage directory_path patch for multi-company S3"

    def _register_hook(self):
        super()._register_hook()
        patch_fs_storage_get_directory_path(self.pool)
        if "fs.storage" not in self.pool:
            _patch_ir_attachment_fs_company(self.pool)
            _patch_assets_bundle_missing_files()
