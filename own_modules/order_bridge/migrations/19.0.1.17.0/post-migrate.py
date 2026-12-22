# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Drop the idempotency-link table that only existed to append reviewing orders."""


def migrate(cr, version):
    if not version:
        return
    cr.execute('DROP TABLE IF EXISTS order_bridge_client_order CASCADE')
    cr.execute(
        """
        DELETE FROM ir_model_fields
         WHERE model = 'order_bridge.client_order'
        """,
    )
    cr.execute(
        """
        DELETE FROM ir_model_constraint
         WHERE model = (
            SELECT id FROM ir_model WHERE model = 'order_bridge.client_order'
         )
        """,
    )
    cr.execute(
        """
        DELETE FROM ir_model_access
         WHERE model_id IN (
            SELECT id FROM ir_model WHERE model = 'order_bridge.client_order'
         )
        """,
    )
    cr.execute(
        """
        DELETE FROM ir_model_relation
         WHERE model IN (
            SELECT id FROM ir_model WHERE model = 'order_bridge.client_order'
         )
        """,
    )
    cr.execute(
        """
        DELETE FROM ir_model_data
         WHERE module = 'order_bridge'
           AND (
                name = 'model_order_bridge_client_order'
                OR name LIKE 'field_order_bridge_client_order%'
                OR name LIKE 'access_order_bridge_client_order%'
                OR name LIKE 'constraint_order_bridge_client_order%'
           )
        """,
    )
    cr.execute("DELETE FROM ir_model WHERE model = 'order_bridge.client_order'")
