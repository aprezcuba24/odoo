# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.http import request


class IrBinary(models.AbstractModel):
    _inherit = 'ir.binary'

    def _find_record(
            self, xmlid=None, res_model='ir.attachment', res_id=None,
            access_token=None, field=None
    ):
        company = self._order_bridge_public_image_company(xmlid, res_model, res_id)
        if company and res_id is not None and res_model in self.env:
            record = self.env[res_model].browse(res_id).exists()
            if record and record.sudo().with_company(company)._can_return_content(
                field, access_token,
            ):
                return record.sudo().with_company(company)
        return super()._find_record(
            xmlid, res_model, res_id, access_token, field=field,
        )

    def _order_bridge_public_image_company(self, xmlid, res_model, res_id):
        """Company bound by ``ir.http`` for a public Tienda Apk ``/web/image``."""
        if xmlid or not request:
            return self.env['res.company']
        bound = getattr(request, 'order_bridge_public_image', None)
        if not bound:
            return self.env['res.company']
        model, bound_id, company = bound
        if model != res_model or bound_id != res_id or not company:
            return self.env['res.company']
        return company
