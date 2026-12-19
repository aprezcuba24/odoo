# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Keep origin municipality IDs on the APK company and copy them to the others."""

from odoo import SUPERUSER_ID, api

from odoo.addons.order_bridge.utils.municipality_company_migrate import (
    migrate_municipalities_to_companies,
)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    migrate_municipalities_to_companies(env)
