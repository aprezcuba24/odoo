# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class CompetitorWatchSite(models.Model):
    _name = 'competitor_watch.site'
    _description = 'Sitio competidor'
    _order = 'name, id'
    _check_company_auto = True

    name = fields.Char(required=True, index=True)
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        ondelete='cascade',
        index=True,
        default=lambda self: self.env.company,
    )
    url = fields.Char(string='URL', required=True)
    adapter_code = fields.Char(string='Código de adaptador', required=True, index=True)
    active = fields.Boolean(default=True)
    metadata = fields.Json(
        string='Metadatos',
        help=(
            'Mapa JSON opaco para el adaptador (sin esquema en el núcleo). '
            'No incluir credenciales, tokens ni datos de login.'
        ),
    )
    metadata_text = fields.Text(
        string='Metadatos (JSON)',
        compute='_compute_metadata_text',
        inverse='_inverse_metadata_text',
        help=(
            'Edición del mapa de metadatos como JSON. Debe ser un objeto `{}` '
            'o quedar vacío. No incluir credenciales, tokens ni datos de login.'
        ),
    )

    @api.depends('metadata')
    def _compute_metadata_text(self):
        for site in self:
            value = site.metadata
            if not value:
                site.metadata_text = ''
            else:
                site.metadata_text = json.dumps(value, ensure_ascii=False, indent=2)

    def _inverse_metadata_text(self):
        for site in self:
            site.metadata = site._parse_metadata_text(site.metadata_text)

    @api.model
    def _parse_metadata_text(self, text):
        raw = (text or '').strip()
        if not raw:
            return False
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValidationError(
                'Los metadatos deben ser JSON válido (un objeto).'
            ) from exc
        self._validate_metadata_value(value)
        return value

    @api.model
    def _validate_metadata_value(self, value):
        if value in (False, None):
            return
        if not isinstance(value, dict):
            raise ValidationError(
                'Los metadatos deben ser un objeto JSON (mapa), no una lista ni un valor suelto.'
            )

    @api.constrains('url')
    def _check_url(self):
        for site in self:
            url = (site.url or '').strip()
            if not url.startswith(('http://', 'https://')):
                raise ValidationError(
                    'La URL debe empezar por http:// o https://.'
                )

    @api.constrains('adapter_code')
    def _check_adapter_code(self):
        for site in self:
            if not (site.adapter_code or '').strip():
                raise ValidationError('El código de adaptador no puede estar vacío.')

    @api.constrains('metadata')
    def _check_metadata(self):
        for site in self:
            self._validate_metadata_value(site.metadata)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalize_site_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        self._normalize_site_vals(vals)
        return super().write(vals)

    @api.model
    def _normalize_site_vals(self, vals):
        if 'url' in vals and vals['url']:
            vals['url'] = vals['url'].strip()
        if 'adapter_code' in vals and vals['adapter_code']:
            vals['adapter_code'] = vals['adapter_code'].strip()
        if 'metadata' in vals:
            value = vals['metadata']
            if value in (False, None, ''):
                vals['metadata'] = False
            else:
                self._validate_metadata_value(value)
