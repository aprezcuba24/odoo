# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Repair per-company municipality catalogs after a partial 19.0.1.14.0 upgrade."""

from odoo import SUPERUSER_ID, api

from odoo.addons.order_bridge.utils.municipality_company_migrate import (
    repair_municipality_companies,
)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    repair_municipality_companies(env)
