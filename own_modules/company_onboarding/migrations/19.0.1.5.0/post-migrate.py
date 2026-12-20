# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Assign company_id on partners so tenant isolation rules can apply."""

from odoo import SUPERUSER_ID, api

from odoo.addons.company_onboarding.hooks import backfill_partner_company_ids


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    backfill_partner_company_ids(env)
