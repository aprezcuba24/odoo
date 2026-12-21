# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Drop the global transfer code unique so codes can repeat across companies."""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        SELECT 1
          FROM information_schema.tables
         WHERE table_name = 'order_bridge_transfer'
        """
    )
    if not cr.fetchone():
        return
    cr.execute(
        """
        SELECT c.conname, pg_get_constraintdef(c.oid)
          FROM pg_constraint c
          JOIN pg_class t ON t.oid = c.conrelid
         WHERE t.relname = 'order_bridge_transfer'
           AND c.contype = 'u'
        """
    )
    for name, definition in cr.fetchall():
        compact = ''.join((definition or '').lower().split())
        if compact == 'unique(transfer_type,code)' or name == (
            'order_bridge_transfer_transfer_type_code_unique'
        ):
            cr.execute(
                f'ALTER TABLE order_bridge_transfer DROP CONSTRAINT IF EXISTS "{name}"'
            )
