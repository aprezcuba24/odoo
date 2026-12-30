# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Keep Odoo system products shared and stamp tenant catalog companies."""

from odoo import SUPERUSER_ID, api

from odoo.addons.company_onboarding.hooks import backfill_product_company_ids


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    backfill_product_company_ids(env)
