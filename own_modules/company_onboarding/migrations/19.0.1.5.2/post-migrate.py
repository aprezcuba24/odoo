# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Allow tenant users to read platform partners/users needed to open forms."""

from odoo import SUPERUSER_ID, api

from odoo.addons.company_onboarding.hooks import apply_tenant_contact_rules


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    apply_tenant_contact_rules(env)
