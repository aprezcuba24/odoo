# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Prepare municipality/neighborhood tables for per-company catalogs."""

from odoo.addons.order_bridge.utils.municipality_company_migrate import (
    snapshot_origin_catalog,
)


def _column_exists(cr, table, column):
    cr.execute(
        """
        SELECT 1
          FROM information_schema.columns
         WHERE table_name = %s
           AND column_name = %s
        """,
        (table, column),
    )
    return bool(cr.fetchone())


def _drop_unique_constraints(cr, table):
    cr.execute(
        """
        SELECT c.conname
          FROM pg_constraint c
          JOIN pg_class t ON t.oid = c.conrelid
         WHERE t.relname = %s
           AND c.contype = 'u'
        """,
        (table,),
    )
    for (name,) in cr.fetchall():
        cr.execute(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "{name}"')


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        SELECT 1
          FROM information_schema.tables
         WHERE table_name = 'order_bridge_municipality'
        """
    )
    if not cr.fetchone():
        return

    snapshot_origin_catalog(cr)

    if not _column_exists(cr, 'order_bridge_municipality', 'company_id'):
        cr.execute(
            'ALTER TABLE order_bridge_municipality ADD COLUMN company_id INTEGER'
        )
    if not _column_exists(cr, 'order_bridge_neighborhood', 'company_id'):
        cr.execute(
            'ALTER TABLE order_bridge_neighborhood ADD COLUMN company_id INTEGER'
        )

    # The old unique(name) blocks copying the same municipality to several companies.
    _drop_unique_constraints(cr, 'order_bridge_municipality')
