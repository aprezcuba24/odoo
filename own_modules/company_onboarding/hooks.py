# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Backfill ``res.partner.company_id`` so tenant record rules can isolate contacts."""

import logging

_logger = logging.getLogger(__name__)

# Core ir.rule xmlids are noupdate; module upgrades skip XML writes, so apply in Python.
TENANT_PARTNER_RULE_DOMAIN = """['|', '|', '|',
    ('company_id', 'in', company_ids),
    ('id', '=', user.partner_id.id),
    ('id', 'in', [
        user.env.ref('base.partner_root').id,
        user.env.ref('base.public_partner').id,
        user.env.ref('base.partner_admin').id,
        user.env.ref('base.template_portal_user_id').sudo().partner_id.id,
    ]),
    ('user_ids.all_group_ids', 'in', [user.env.ref('base.group_system').id]),
]"""

TENANT_USERS_RULE_DOMAIN = """['|', '|', '|',
    ('company_ids', 'in', company_ids),
    ('id', '=', user.id),
    ('id', 'in', [
        user.env.ref('base.user_root').id,
        user.env.ref('base.public_user').id,
        user.env.ref('base.template_portal_user_id').id,
    ]),
    ('all_group_ids', 'in', [user.env.ref('base.group_system').id]),
]"""

CORE_PARTNER_RULE_DOMAIN = (
    "['|', '|', ('partner_share', '=', False), "
    "('company_id', 'parent_of', company_ids), ('company_id', '=', False)]"
)
CORE_USERS_RULE_DOMAIN = "['|', ('share', '=', False), ('company_ids', 'in', company_ids)]"


def apply_tenant_contact_rules(env):
    """Replace noupdate core partner/user rules so platform contacts stay readable."""
    partner_rule = env.ref('base.res_partner_rule', raise_if_not_found=False)
    users_rule = env.ref('base.res_users_rule', raise_if_not_found=False)
    if partner_rule:
        partner_rule.sudo().write({'domain_force': TENANT_PARTNER_RULE_DOMAIN})
    if users_rule:
        users_rule.sudo().write({'domain_force': TENANT_USERS_RULE_DOMAIN})
    env.registry.clear_cache()


def restore_core_contact_rules(env):
    """Put Odoo core partner/user company rules back when the module is removed."""
    partner_rule = env.ref('base.res_partner_rule', raise_if_not_found=False)
    users_rule = env.ref('base.res_users_rule', raise_if_not_found=False)
    if partner_rule:
        partner_rule.sudo().write({'domain_force': CORE_PARTNER_RULE_DOMAIN})
    if users_rule:
        users_rule.sudo().write({'domain_force': CORE_USERS_RULE_DOMAIN})
    env.registry.clear_cache()


def backfill_partner_company_ids(env):
    """Stamp company on company/user partners and infer it for commercial contacts."""
    cr = env.cr
    env['res.partner'].flush_model(['company_id'])
    env['res.users'].flush_model(['company_id', 'partner_id', 'share'])
    env['res.company'].flush_model(['partner_id'])

    cr.execute(
        """
        UPDATE res_partner AS partner
           SET company_id = company.id
          FROM res_company AS company
         WHERE company.partner_id = partner.id
           AND partner.company_id IS DISTINCT FROM company.id
        """
    )
    company_partner_count = cr.rowcount

    cr.execute(
        """
        UPDATE res_partner AS partner
           SET company_id = users.company_id
          FROM res_users AS users
         WHERE users.partner_id = partner.id
           AND users.company_id IS NOT NULL
           AND partner.company_id IS DISTINCT FROM users.company_id
           AND NOT EXISTS (
                SELECT 1 FROM res_company AS company
                 WHERE company.partner_id = partner.id
           )
        """
    )
    user_partner_count = cr.rowcount

    device_count = 0
    if 'order_bridge.device' in env:
        env['order_bridge.device'].flush_model(['partner_id', 'company_id'])
        cr.execute(
            """
            UPDATE res_partner AS partner
               SET company_id = scoped.company_id
              FROM (
                    SELECT partner_id, MIN(company_id) AS company_id
                      FROM order_bridge_device
                     WHERE partner_id IS NOT NULL
                       AND company_id IS NOT NULL
                     GROUP BY partner_id
                    HAVING COUNT(DISTINCT company_id) = 1
                   ) AS scoped
             WHERE partner.id = scoped.partner_id
               AND partner.company_id IS DISTINCT FROM scoped.company_id
               AND NOT EXISTS (
                    SELECT 1 FROM res_users AS users
                     WHERE users.partner_id = partner.id
                       AND users.share IS FALSE
               )
               AND NOT EXISTS (
                    SELECT 1 FROM res_company AS company
                     WHERE company.partner_id = partner.id
               )
            """
        )
        device_count = cr.rowcount

    order_count = _backfill_partners_from_unique_company(
        cr,
        """
        SELECT partner_id, MIN(company_id) AS company_id
          FROM sale_order
         WHERE partner_id IS NOT NULL
           AND company_id IS NOT NULL
         GROUP BY partner_id
        HAVING COUNT(DISTINCT company_id) = 1
        """,
        table_name='sale_order',
    )
    pos_count = _backfill_partners_from_unique_company(
        cr,
        """
        SELECT partner_id, MIN(company_id) AS company_id
          FROM pos_order
         WHERE partner_id IS NOT NULL
           AND company_id IS NOT NULL
         GROUP BY partner_id
        HAVING COUNT(DISTINCT company_id) = 1
        """,
        table_name='pos_order',
    )

    cr.execute(
        """
        UPDATE res_partner AS partner
           SET company_id = creator.company_id
          FROM res_users AS creator
         WHERE partner.company_id IS NULL
           AND partner.create_uid = creator.id
           AND creator.share IS FALSE
           AND creator.company_id IS NOT NULL
           AND NOT EXISTS (
                SELECT 1 FROM res_company_users_rel AS rel
                 WHERE rel.user_id = creator.id
                   AND rel.cid <> creator.company_id
           )
           AND NOT EXISTS (
                SELECT 1 FROM res_users AS users
                 WHERE users.partner_id = partner.id
                   AND users.share IS FALSE
           )
           AND NOT EXISTS (
                SELECT 1 FROM res_company AS company
                 WHERE company.partner_id = partner.id
           )
        """
    )
    creator_count = cr.rowcount

    env['res.partner'].invalidate_model(['company_id'])
    _logger.info(
        'company_onboarding: backfilled partner company_id '
        '(company=%s user=%s device=%s sale=%s pos=%s creator=%s)',
        company_partner_count,
        user_partner_count,
        device_count,
        order_count,
        pos_count,
        creator_count,
    )
    return (
        company_partner_count
        + user_partner_count
        + device_count
        + order_count
        + pos_count
        + creator_count
    )


def _table_exists(cr, table_name):
    cr.execute(
        """
        SELECT 1
          FROM information_schema.tables
         WHERE table_name = %s
        """,
        [table_name],
    )
    return bool(cr.fetchone())


def _backfill_partners_from_unique_company(cr, scoped_sql, table_name):
    if not _table_exists(cr, table_name):
        return 0
    cr.execute(
        """
        UPDATE res_partner AS partner
           SET company_id = scoped.company_id
          FROM (
        """
        + scoped_sql
        + """
               ) AS scoped
         WHERE partner.company_id IS NULL
           AND partner.id = scoped.partner_id
           AND NOT EXISTS (
                SELECT 1 FROM res_users AS users
                 WHERE users.partner_id = partner.id
                   AND users.share IS FALSE
           )
           AND NOT EXISTS (
                SELECT 1 FROM res_company AS company
                 WHERE company.partner_id = partner.id
           )
        """
    )
    return cr.rowcount


def post_init_hook(env):
    """Odoo 19 passes ``env`` to ``post_init_hook`` (see odoo/modules/loading.py)."""
    backfill_partner_company_ids(env)
    apply_tenant_contact_rules(env)


def uninstall_hook(env):
    """Odoo 19 passes ``env`` to ``uninstall_hook``."""
    restore_core_contact_rules(env)
