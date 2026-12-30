# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Assign company_id on products so tenant isolation rules can apply."""

from odoo import SUPERUSER_ID, api

from odoo.addons.company_onboarding.hooks import backfill_product_company_ids


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    backfill_product_company_ids(env)
