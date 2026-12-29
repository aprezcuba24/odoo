# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
import xmlrpc.client

from odoo import Command, http
from odoo.exceptions import AccessDenied
from odoo.tests.common import HttpCase, get_db_name, tagged

from odoo.addons.merchant_store.utils.constants import MERCHANT_STORE_ADMIN_SCOPE


@tagged('post_install', '-at_install')
class TestMerchantStoreApiLogin(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.company_a = Company.create({
            'name': 'API Login Co A',
            'order_bridge_slug': 'api-login-co-a',
        })
        cls._enable_merchant_store_app(cls.company_a)
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('merchant_store.group_merchant_store_user')
        group_base = cls.env.ref('base.group_user')
        cls.api_group = cls.env.ref('merchant_store.group_merchant_store_api')
        cls.staff_a = Users.create({
            'name': 'API Login Staff A',
            'login': 'api_login_staff_a',
            'password': 'api_login_staff_a',
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([group_base.id, group_user.id])],
        })
        cls.api_password = 'responsable_login_a'
        cls.api_user = Users.create({
            'name': 'Responsable Login A',
            'login': 'responsable_login_a',
            'password': cls.api_password,
            'company_id': cls.company_a.id,
            'company_ids': [Command.set([cls.company_a.id])],
            'group_ids': [Command.set([cls.api_group.id])],
        })

    @classmethod
    def _enable_merchant_store_app(cls, company):
        optional = cls.env['ir.model.data'].sudo().search([
            ('module', '=', 'company_onboarding'),
            ('name', '=', 'optional_app_merchant_store'),
        ], limit=1)
        if not optional:
            return
        app = cls.env['company.optional.app'].browse(optional.res_id)
        if app.exists() and app not in company.optional_app_ids:
            company.write({'optional_app_ids': [Command.link(app.id)]})

    def _disable_merchant_store_app(self, company):
        optional = self.env['ir.model.data'].sudo().search([
            ('module', '=', 'company_onboarding'),
            ('name', '=', 'optional_app_merchant_store'),
        ], limit=1)
        if not optional:
            self.skipTest('company_onboarding no está instalado')
        app = self.env['company.optional.app'].browse(optional.res_id)
        if app.exists() and app in company.optional_app_ids:
            company.write({'optional_app_ids': [Command.unlink(app.id)]})

    def _login(self, login, password):
        return self.url_open(
            '/api/merchant_store/admin/login',
            data=json.dumps({'login': login, 'password': password}),
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )

    def _login_ok(self):
        res = self._login(self.api_user.login, self.api_password)
        self.assertEqual(res.status_code, 200, res.text)
        payload = res.json()
        self.assertEqual(payload['token_type'], 'Bearer')
        self.assertEqual(payload['scope'], MERCHANT_STORE_ADMIN_SCOPE)
        self.assertTrue(payload['access_token'])
        self.assertTrue(payload['expires_at'])
        return payload['access_token']

    def _xmlrpc_authenticate(self, password):
        payload = xmlrpc.client.dumps(
            (get_db_name(), self.api_user.login, password, {}),
            methodname='authenticate',
            allow_none=True,
        )
        res = self.url_open(
            '/xmlrpc/2/common',
            data=payload,
            headers={'Content-Type': 'text/xml'},
            timeout=60,
        )
        self.assertEqual(res.status_code, 200, res.text)
        return xmlrpc.client.loads(res.content)[0][0]

    def test_api_group_allows_ninety_day_keys(self):
        self.assertEqual(self.api_group.api_key_duration, 90.0)

    def test_login_returns_scoped_bearer_key(self):
        token = self._login_ok()
        Apikeys = self.env['res.users.apikeys']
        self.assertEqual(
            Apikeys._check_credentials(scope=MERCHANT_STORE_ADMIN_SCOPE, key=token),
            self.api_user.id,
        )
        self.assertFalse(Apikeys._check_credentials(scope='rpc', key=token))
        second = self._login_ok()
        self.assertNotEqual(token, second)
        self.assertEqual(
            Apikeys._check_credentials(scope=MERCHANT_STORE_ADMIN_SCOPE, key=second),
            self.api_user.id,
        )

    def test_login_rejects_staff_and_bad_password(self):
        staff = self._login(self.staff_a.login, 'api_login_staff_a')
        self.assertEqual(staff.status_code, 401, staff.text)
        self.assertEqual(staff.json()['error'], 'unauthorized')

        bad = self._login(self.api_user.login, 'wrong-password')
        self.assertEqual(bad.status_code, 401, bad.text)
        self.assertEqual(bad.json()['error'], 'unauthorized')
        self.assertEqual(staff.json(), bad.json())

        unknown = self._login('no_such_merchant_api_user', 'wrong-password')
        self.assertEqual(unknown.status_code, 401, unknown.text)
        self.assertEqual(unknown.json(), bad.json())

    def test_admin_login_env_accepts_api_password(self):
        user = self.env['res.users'].merchant_store_authenticate_admin(
            self.api_user.login,
            self.api_password,
        )
        self.assertEqual(user, self.api_user)

    def test_interactive_and_rpc_password_are_rejected(self):
        credential = {
            'type': 'password',
            'login': self.api_user.login,
            'password': self.api_password,
        }
        api_user = self.api_user.with_user(self.api_user)
        with self.assertRaises(AccessDenied):
            api_user._check_credentials(credential, {'interactive': True})
        with self.assertRaises(AccessDenied):
            api_user._check_credentials(credential, {'interactive': False})
        self.assertTrue(api_user._rpc_api_keys_only())

        auth_info = api_user._check_credentials(credential, {
            'interactive': False,
            'merchant_store_admin_login': True,
        })
        self.assertEqual(auth_info['uid'], self.api_user.id)

    def test_web_login_and_session_authenticate_are_rejected(self):
        self.authenticate(None, None)
        self.url_open('/web/login')
        res = self.url_open('/web/login', data={
            'csrf_token': http.Request.csrf_token(self),
            'login': self.api_user.login,
            'password': self.api_password,
        })
        self.assertIn('/web/login', res.url)
        home = self.url_open('/web')
        self.assertIn('/web/login', home.url)

        payload = json.dumps({
            'jsonrpc': '2.0',
            'method': 'call',
            'params': {
                'db': get_db_name(),
                'login': self.api_user.login,
                'password': self.api_password,
            },
            'id': None,
        })
        session_res = self.url_open(
            '/web/session/authenticate',
            data=payload,
            headers={'Content-Type': 'application/json'},
            timeout=60,
        )
        body = session_res.json()
        self.assertTrue(body.get('error') or not (body.get('result') or {}).get('uid'))
        home = self.url_open('/web')
        self.assertIn('/web/login', home.url)

    def test_json2_and_xmlrpc_reject_api_account(self):
        token = self._login_ok()
        json2 = self.url_open(
            '/json/2/res.users/context_get',
            data='{}',
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
            },
            timeout=60,
        )
        self.assertIn(json2.status_code, (401, 403), json2.text)

        self.assertFalse(self._xmlrpc_authenticate(self.api_password))
        self.assertFalse(self._xmlrpc_authenticate(token))

    def test_device_bearer_is_not_admin_scope(self):
        device_key = str(uuid.uuid4())
        self.assertFalse(
            self.env['res.users.apikeys']._check_credentials(
                scope=MERCHANT_STORE_ADMIN_SCOPE,
                key=device_key,
            ),
        )
        token = self._login_ok()
        client = self.url_open(
            '/api/merchant_store/orders',
            headers={'Authorization': f'Bearer {token}'},
            timeout=60,
        )
        self.assertEqual(client.status_code, 401, client.text)

    def test_login_returns_404_when_merchant_store_is_off(self):
        self._disable_merchant_store_app(self.company_a)
        try:
            res = self._login(self.api_user.login, self.api_password)
            self.assertEqual(res.status_code, 404, res.text)
            self.assertEqual(res.json()['error'], 'not_found')
        finally:
            self._enable_merchant_store_app(self.company_a)
