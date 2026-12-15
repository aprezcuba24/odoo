# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.competitor_watch.adapters import ADAPTERS, get_adapter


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
    adapter_code = fields.Selection(
        selection='_selection_adapter_code',
        string='Adaptador',
        required=True,
        index=True,
    )
    adapter_setup_help = fields.Html(
        string='Cómo configurar el adaptador',
        compute='_compute_adapter_setup_help',
        sanitize=True,
    )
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
    report_ids = fields.One2many(
        'competitor_watch.report',
        'site_id',
        string='Corridas',
    )
    report_count = fields.Integer(
        string='Nº corridas',
        compute='_compute_report_count',
    )

    @api.model
    def _selection_adapter_code(self):
        items = []
        for code, adapter_cls in sorted(ADAPTERS.items()):
            label = (getattr(adapter_cls, 'label', None) or '').strip() or code
            items.append((code, label))
        return items

    @api.depends('adapter_code')
    def _compute_adapter_setup_help(self):
        for site in self:
            adapter_cls = ADAPTERS.get((site.adapter_code or '').strip())
            help_html = ''
            if adapter_cls is not None:
                help_html = (getattr(adapter_cls, 'setup_help', None) or '').strip()
            site.adapter_setup_help = help_html or False

    @api.depends('report_ids')
    def _compute_report_count(self):
        for site in self:
            site.report_count = len(site.report_ids)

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

    def action_open_reports(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Corridas',
            'res_model': 'competitor_watch.report',
            'view_mode': 'list,form',
            'domain': [('site_id', '=', self.id)],
            'context': {
                'default_site_id': self.id,
                'default_company_id': self.company_id.id,
                'create': False,
            },
        }

    def action_launch(self):
        """Launch a synchronous run for this site and return the report form."""
        self.ensure_one()
        if not self.active:
            raise UserError(_('No se puede lanzar una corrida en un sitio deshabilitado.'))

        launched_at = fields.Datetime.now()
        report = self.env['competitor_watch.report'].create({
            'name': f'{self.name} — {fields.Datetime.to_string(launched_at)}',
            'company_id': self.company_id.id,
            'site_id': self.id,
            'launched_at': launched_at,
            'user_id': self.env.user.id,
            'state': 'done',
        })

        try:
            offer_vals_list = self._run_adapter_for_report(report)
        except Exception as exc:
            report.write({
                'state': 'failed',
                'error_message': str(exc),
            })
            return self._action_open_report(report)

        if offer_vals_list:
            self.env['competitor_watch.offer'].create(offer_vals_list)
            self.env['competitor_watch.equivalence'].assign_for_report(report)
        report._build_category_summaries()
        return self._action_open_report(report)

    def _action_open_report(self, report):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Corrida',
            'res_model': 'competitor_watch.report',
            'res_id': report.id,
            'view_mode': 'form',
            'target': 'current',
            'context': {'create': False},
        }

    def _run_adapter_for_report(self, report):
        """Resolve adapter, validate metadata and payload; return offer vals."""
        self.ensure_one()
        adapter = get_adapter(self.adapter_code)
        if adapter is None:
            raise UserError(
                _('Adaptador desconocido: %(code)s')
                % {'code': self.adapter_code}
            )

        missing = self._missing_required_metadata_keys(adapter.required_metadata_keys)
        if missing:
            raise UserError(
                _('Faltan metadatos exigidos por el adaptador: %(keys)s')
                % {'keys': ', '.join(missing)}
            )

        raw_offers = adapter.fetch_offers(self)
        return self._normalize_raw_offers(report, raw_offers)

    def _missing_required_metadata_keys(self, required_keys):
        metadata = self.metadata or {}
        missing = []
        for key in required_keys or ():
            value = metadata.get(key)
            if value in (None, False, ''):
                missing.append(key)
            elif isinstance(value, str) and not value.strip():
                missing.append(key)
        return missing

    def _normalize_raw_offers(self, report, raw_offers):
        if raw_offers is None:
            raw_offers = []
        if not isinstance(raw_offers, (list, tuple)):
            raise UserError(_('El adaptador debe devolver una lista de ofertas.'))

        seen_external_ids = set()
        vals_list = []
        for index, raw in enumerate(raw_offers):
            if not isinstance(raw, dict):
                raise UserError(
                    _('La oferta en la posición %(index)s no es un objeto.')
                    % {'index': index}
                )
            name = (raw.get('name') or '')
            if isinstance(name, str):
                name = name.strip()
            else:
                name = str(name).strip() if name else ''
            if not name:
                raise UserError(
                    _('La oferta en la posición %(index)s no tiene nombre.')
                    % {'index': index}
                )

            price = raw.get('price')
            try:
                price = float(price)
            except (TypeError, ValueError) as exc:
                raise UserError(
                    _('La oferta «%(name)s» tiene un precio inválido.')
                    % {'name': name}
                ) from exc
            if price < 0:
                raise UserError(
                    _('La oferta «%(name)s» tiene un precio negativo.')
                    % {'name': name}
                )

            currency = raw.get('currency')
            if currency in (None, False):
                currency = ''
            currency = str(currency).strip().upper()
            if not currency:
                raise UserError(
                    _('La oferta «%(name)s» no tiene moneda.')
                    % {'name': name}
                )

            external_id = raw.get('external_id')
            if external_id in (None, False):
                external_id = ''
            external_id = str(external_id).strip()
            if not external_id:
                raise UserError(
                    _('La oferta «%(name)s» no tiene identificador externo.')
                    % {'name': name}
                )
            if external_id in seen_external_ids:
                raise UserError(
                    _(
                        'Identificador externo duplicado en la corrida: %(external_id)s'
                    )
                    % {'external_id': external_id}
                )
            seen_external_ids.add(external_id)

            url = raw.get('url') or False
            if url:
                url = str(url).strip() or False

            barcode = raw.get('barcode') or False
            if barcode:
                barcode = str(barcode).strip() or False

            category_external_id = raw.get('category_external_id') or False
            if category_external_id:
                category_external_id = str(category_external_id).strip() or False

            category_name = raw.get('category_name') or False
            if category_name:
                category_name = str(category_name).strip() or False

            vals_list.append({
                'report_id': report.id,
                'company_id': report.company_id.id,
                'name': name,
                'price': price,
                'currency': currency,
                'external_id': external_id,
                'url': url,
                'barcode': barcode,
                'category_external_id': category_external_id,
                'category_name': category_name,
            })
        return vals_list
