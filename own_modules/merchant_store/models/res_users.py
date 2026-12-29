# Part of Odoo. See LICENSE file for full copyright and licensing details.

import datetime as dt

from odoo import _, api, fields, models
from odoo.exceptions import AccessDenied, AccessError, ValidationError
from odoo.fields import Command, Domain

from ..utils.constants import (
    MERCHANT_STORE_ADMIN_LOGIN_ENV,
    MERCHANT_STORE_ADMIN_SCOPE,
)

_API_USER_UI_CONTEXT = 'merchant_store_api_user'
_API_USER_WRITE_FIELDS = frozenset({
    'name',
    'login',
    'password',
    'new_password',
    'company_id',
    'active',
    'merchant_store_merchant_ids',
})


class ResUsers(models.Model):
    _inherit = 'res.users'

    merchant_store_is_api_user = fields.Boolean(
        string='Cuenta API de comercio',
        compute='_compute_merchant_store_is_api_user',
        store=True,
        index=True,
    )
    merchant_store_merchant_ids = fields.Many2many(
        'merchant_store.merchant',
        'merchant_store_merchant_res_users_rel',
        'user_id',
        'merchant_id',
        string='Comercios asignados',
        bypass_search_access=True,
        context={
            'active_test': False,
            'merchant_store_show_inactive': True,
        },
    )

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + [
            'merchant_store_is_api_user',
            'merchant_store_merchant_ids',
        ]

    def _merchant_store_api_group(self):
        return self.env.ref('merchant_store.group_merchant_store_api')

    def _merchant_store_api_forbidden_groups(self):
        xmlids = (
            'base.group_user',
            'base.group_portal',
            'base.group_public',
            'merchant_store.group_merchant_store_user',
            'merchant_store.group_merchant_store_manager',
        )
        return self.env['res.groups'].browse([
            self.env.ref(xmlid).id for xmlid in xmlids
        ])

    @api.depends('group_ids', 'group_ids.all_implied_ids')
    def _compute_merchant_store_is_api_user(self):
        api_group = self.env.ref(
            'merchant_store.group_merchant_store_api',
            raise_if_not_found=False,
        )
        for user in self:
            user.merchant_store_is_api_user = bool(api_group) and api_group in user.all_group_ids

    @api.model
    def _merchant_store_recompute_is_api_user(self):
        users = self.sudo().with_context(active_test=False).search([])
        self.env.add_to_compute(self._fields['merchant_store_is_api_user'], users)

    def _merchant_store_api_user_ui_active(self):
        return bool(self.env.context.get(_API_USER_UI_CONTEXT)) and not self.env.su

    def _merchant_store_check_api_user_operator(self):
        if not (
            self.env.user.has_group('merchant_store.group_merchant_store_user')
            or self.env.user.has_group('base.group_system')
        ):
            raise AccessError(_(
                'Solo el personal de Comercios puede gestionar cuentas API de comercio.',
            ))

    def _merchant_store_operator_company_ids(self):
        return self.env.user.company_ids.ids

    def _merchant_store_prepare_api_user_vals(self, vals, creating=False):
        allowed_companies = self._merchant_store_operator_company_ids()
        clean = {
            key: vals[key]
            for key in _API_USER_WRITE_FIELDS
            if key in vals
        }
        # En Odoo 19, escribir ``new_password`` deja el valor en caché y no
        # dispara ``_set_password``, así que el hash no llega a ``res_users``.
        # El formulario de Responsables usa ese campo; persistimos por ``password``.
        new_password = clean.pop('new_password', None)
        if new_password:
            clean['password'] = new_password
        company_id = clean.get('company_id') or (self.env.company.id if creating else None)
        if company_id:
            if company_id not in allowed_companies:
                raise AccessError(_(
                    'La cuenta API de comercio debe pertenecer a una compañía del operador.',
                ))
            clean['company_id'] = company_id
            clean['company_ids'] = [Command.set([company_id])]
        if creating:
            if not clean.get('name') or not clean.get('login'):
                raise ValidationError(_(
                    'La cuenta API de comercio necesita nombre y usuario.',
                ))
            clean.setdefault('active', True)
            clean['group_ids'] = [Command.set([self._merchant_store_api_group().id])]
        return clean

    def _merchant_store_check_api_user_targets(self):
        allowed_companies = set(self._merchant_store_operator_company_ids())
        api_group = self._merchant_store_api_group()
        for user in self.sudo():
            if api_group not in user.all_group_ids:
                raise AccessError(_(
                    'Solo se pueden editar cuentas API de comercio.',
                ))
            if user.company_id.id not in allowed_companies:
                raise AccessError(_(
                    'La cuenta API de comercio debe pertenecer a una compañía del operador.',
                ))

    def _merchant_store_create_api_users(self, vals_list):
        self._merchant_store_check_api_user_operator()
        clean_vals = [
            self._merchant_store_prepare_api_user_vals(vals, creating=True)
            for vals in vals_list
        ]
        users = super(
            ResUsers,
            self.sudo().with_context(no_reset_password=True),
        ).create(clean_vals)
        return users.with_env(self.env)

    def _merchant_store_write_api_users(self, vals):
        self._merchant_store_check_api_user_operator()
        self._merchant_store_check_api_user_targets()
        clean = self._merchant_store_prepare_api_user_vals(vals, creating=False)
        if not clean:
            return True
        return super(
            ResUsers,
            self.sudo().with_context(no_reset_password=True),
        ).write(clean)

    @api.model_create_multi
    def create(self, vals_list):
        if self._merchant_store_api_user_ui_active():
            return self._merchant_store_create_api_users(vals_list)
        return super().create(vals_list)

    def write(self, vals):
        if self._merchant_store_api_user_ui_active():
            return self._merchant_store_write_api_users(vals)
        return super().write(vals)

    @api.model
    def _search(
        self,
        domain,
        offset=0,
        limit=None,
        order=None,
        *,
        active_test=True,
        bypass_access=False,
    ):
        if self._merchant_store_api_user_ui_active():
            domain = Domain.AND([
                Domain(domain),
                Domain('merchant_store_is_api_user', '=', True),
                Domain('company_id', 'in', self._merchant_store_operator_company_ids()),
            ])
        return super()._search(
            domain,
            offset=offset,
            limit=limit,
            order=order,
            active_test=active_test,
            bypass_access=bypass_access,
        )

    @api.constrains('group_ids')
    def _check_merchant_store_api_user_groups(self):
        api_group = self._merchant_store_api_group()
        forbidden = self._merchant_store_api_forbidden_groups()
        for user in self:
            if api_group not in user.all_group_ids:
                continue
            mixed = user.all_group_ids & forbidden
            if mixed:
                raise ValidationError(_(
                    'La cuenta API de comercio %(user)s no puede tener grupos de acceso interno, portal ni personal de Comercios.',
                    user=user.login,
                ))

    @api.constrains('merchant_store_merchant_ids', 'company_id', 'group_ids')
    def _check_merchant_store_api_user_merchants(self):
        api_group = self._merchant_store_api_group()
        for user in self:
            merchants = user.merchant_store_merchant_ids
            if not merchants:
                continue
            if api_group not in user.all_group_ids:
                raise ValidationError(_(
                    'Solo las cuentas API de comercio pueden tener comercios asignados.',
                ))
            foreign = merchants.filtered(lambda merchant: merchant.company_id != user.company_id)
            if foreign:
                raise ValidationError(_(
                    'Los comercios asignados a %(user)s deben pertenecer a la misma compañía de la cuenta.',
                    user=user.login,
                ))

    def _rpc_api_keys_only(self):
        if self.sudo().merchant_store_is_api_user:
            return True
        return super()._rpc_api_keys_only()

    def _check_credentials(self, credential, env):
        env = env or {}
        if self.sudo().merchant_store_is_api_user:
            if env.get(MERCHANT_STORE_ADMIN_LOGIN_ENV):
                return super()._check_credentials(
                    credential,
                    {**env, 'interactive': True},
                )
            if env.get('interactive', True):
                raise AccessDenied()
        return super()._check_credentials(credential, env)

    @api.model
    def merchant_store_authenticate_admin(self, login, password):
        """Return the active API merchant user, or an empty recordset."""
        credential = {'login': login, 'password': password, 'type': 'password'}
        try:
            auth_info = self.authenticate(credential, {
                'interactive': False,
                MERCHANT_STORE_ADMIN_LOGIN_ENV: True,
            })
        except AccessDenied:
            return self.browse()
        user = self.sudo().browse(auth_info['uid']).exists()
        if not user or not user.active or not user.merchant_store_is_api_user:
            return self.browse()
        return user

    def merchant_store_issue_admin_key(self):
        """Create a scoped admin API key for this merchant API account."""
        self.ensure_one()
        duration = self._merchant_store_api_group().sudo().api_key_duration or 90.0
        expires_at = fields.Datetime.now() + dt.timedelta(days=duration)
        expires_at -= dt.timedelta(minutes=1)
        # sudo: API accounts cannot read res.groups; keep uid so the key belongs to this user.
        key = self.env(user=self.id, su=True)['res.users.apikeys']._generate(
            MERCHANT_STORE_ADMIN_SCOPE,
            _('API administración de comercio'),
            expires_at,
        )
        return key, expires_at
