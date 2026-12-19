# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Copy the former global municipality catalog to every company and remap FKs."""

import logging

_logger = logging.getLogger(__name__)

ORIGIN_MUNICIPALITY_TABLE = 'order_bridge_municipality_origin'
ORIGIN_NEIGHBORHOOD_TABLE = 'order_bridge_neighborhood_origin'


def _table_exists(cr, table):
    cr.execute(
        """
        SELECT 1
          FROM information_schema.tables
         WHERE table_name = %s
        """,
        (table,),
    )
    return bool(cr.fetchone())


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


def catalog_company_id(env):
    """Company used by the APK catalog: the only company, else ``base.main_company``."""
    env.cr.execute('SELECT id FROM res_company ORDER BY id')
    company_ids = [row[0] for row in env.cr.fetchall()]
    if len(company_ids) == 1:
        return company_ids[0]
    company = env.ref('base.main_company', raise_if_not_found=False)
    if company:
        return company.id
    return company_ids[0] if company_ids else None


def snapshot_origin_catalog(cr):
    """Persist current municipality/neighborhood IDs before Odoo fills ``company_id``."""
    if not _table_exists(cr, 'order_bridge_municipality'):
        return
    cr.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {ORIGIN_MUNICIPALITY_TABLE} (
            id INTEGER PRIMARY KEY
        )
        """
    )
    cr.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {ORIGIN_NEIGHBORHOOD_TABLE} (
            id INTEGER PRIMARY KEY
        )
        """
    )
    cr.execute(f'TRUNCATE {ORIGIN_MUNICIPALITY_TABLE}')
    cr.execute(f'TRUNCATE {ORIGIN_NEIGHBORHOOD_TABLE}')
    cr.execute(
        f"""
        INSERT INTO {ORIGIN_MUNICIPALITY_TABLE} (id)
        SELECT id FROM order_bridge_municipality
        """
    )
    if _table_exists(cr, 'order_bridge_neighborhood'):
        cr.execute(
            f"""
            INSERT INTO {ORIGIN_NEIGHBORHOOD_TABLE} (id)
            SELECT id FROM order_bridge_neighborhood
            """
        )


def drop_origin_catalog_tables(cr):
    cr.execute(f'DROP TABLE IF EXISTS {ORIGIN_MUNICIPALITY_TABLE}')
    cr.execute(f'DROP TABLE IF EXISTS {ORIGIN_NEIGHBORHOOD_TABLE}')


def _fetch_ids(cr, query, params=None):
    cr.execute(query, params or ())
    return [row[0] for row in cr.fetchall()]


def _load_origin_ids(cr):
    """Return origin municipality/neighborhood IDs and whether a snapshot was used."""
    if _table_exists(cr, ORIGIN_MUNICIPALITY_TABLE):
        mun_ids = _fetch_ids(
            cr, f'SELECT id FROM {ORIGIN_MUNICIPALITY_TABLE} ORDER BY id'
        )
        nbh_ids = []
        if _table_exists(cr, ORIGIN_NEIGHBORHOOD_TABLE):
            nbh_ids = _fetch_ids(
                cr, f'SELECT id FROM {ORIGIN_NEIGHBORHOOD_TABLE} ORDER BY id'
            )
        if mun_ids:
            extra_nbh = _fetch_ids(
                cr,
                """
                SELECT id
                  FROM order_bridge_neighborhood
                 WHERE municipality_id IN %s
                 ORDER BY id
                """,
                (tuple(mun_ids),),
            )
            nbh_ids = sorted(set(nbh_ids) | set(extra_nbh))
        return mun_ids, nbh_ids, True

    if not _column_exists(cr, 'order_bridge_municipality', 'company_id'):
        return [], [], False

    mun_ids = _fetch_ids(
        cr,
        'SELECT id FROM order_bridge_municipality WHERE company_id IS NULL ORDER BY id',
    )
    if mun_ids:
        nbh_ids = _fetch_ids(
            cr,
            """
            SELECT id
              FROM order_bridge_neighborhood
             WHERE company_id IS NULL
                OR municipality_id IN %s
             ORDER BY id
            """,
            (tuple(mun_ids),),
        )
    elif _column_exists(cr, 'order_bridge_neighborhood', 'company_id'):
        nbh_ids = _fetch_ids(
            cr,
            'SELECT id FROM order_bridge_neighborhood WHERE company_id IS NULL ORDER BY id',
        )
        if nbh_ids:
            mun_ids = _fetch_ids(
                cr,
                """
                SELECT DISTINCT municipality_id
                  FROM order_bridge_neighborhood
                 WHERE id IN %s
                   AND municipality_id IS NOT NULL
                 ORDER BY municipality_id
                """,
                (tuple(nbh_ids),),
            )
    else:
        nbh_ids = []
    return mun_ids, nbh_ids, False


def _company_ids(cr):
    return _fetch_ids(cr, 'SELECT id FROM res_company ORDER BY id')


def _fill_neighborhood_company(cr):
    if not _column_exists(cr, 'order_bridge_neighborhood', 'company_id'):
        return
    cr.execute(
        """
        UPDATE order_bridge_neighborhood n
           SET company_id = m.company_id
          FROM order_bridge_municipality m
         WHERE n.municipality_id = m.id
           AND (n.company_id IS NULL OR n.company_id <> m.company_id)
        """
    )


def _assign_origin_to_catalog(cr, mun_ids, catalog_id):
    if not mun_ids or not catalog_id:
        return
    cr.execute(
        """
        UPDATE order_bridge_municipality
           SET company_id = %s
         WHERE id IN %s
        """,
        (catalog_id, tuple(mun_ids)),
    )
    _fill_neighborhood_company(cr)


def _ensure_municipality_copy(env, source_mun, company_id, mun_map, nbh_map):
    Municipality = env['order_bridge.municipality'].sudo().with_context(active_test=False)
    Neighborhood = env['order_bridge.neighborhood'].sudo().with_context(active_test=False)
    existing = Municipality.search(
        [('company_id', '=', company_id), ('name', '=', source_mun.name)],
        limit=1,
    )
    if existing:
        target_mun = existing
    else:
        target_mun = Municipality.create({
            'name': source_mun.name,
            'description': source_mun.description,
            'active': source_mun.active,
            'company_id': company_id,
        })
    mun_map[(source_mun.id, company_id)] = target_mun.id

    source_neighborhoods = Neighborhood.search([('municipality_id', '=', source_mun.id)])
    for source_nbh in source_neighborhoods:
        existing_nbh = Neighborhood.search(
            [
                ('municipality_id', '=', target_mun.id),
                ('name', '=', source_nbh.name),
            ],
            limit=1,
        )
        if existing_nbh:
            target_nbh = existing_nbh
        else:
            target_nbh = Neighborhood.create({
                'name': source_nbh.name,
                'description': source_nbh.description,
                'active': source_nbh.active,
                'municipality_id': target_mun.id,
            })
        nbh_map[(source_nbh.id, company_id)] = target_nbh.id
    return target_mun


def _copy_origin_to_companies(env, mun_ids, catalog_id, company_ids):
    mun_map = {}
    nbh_map = {}
    if not mun_ids:
        return mun_map, nbh_map

    Municipality = env['order_bridge.municipality'].sudo().with_context(active_test=False)
    Neighborhood = env['order_bridge.neighborhood'].sudo().with_context(active_test=False)
    origin_muns = Municipality.browse(mun_ids).exists()
    origin_nbhs = Neighborhood.search([('municipality_id', 'in', mun_ids)])

    for mun in origin_muns:
        mun_map[(mun.id, catalog_id)] = mun.id
    for nbh in origin_nbhs:
        nbh_map[(nbh.id, catalog_id)] = nbh.id

    for company_id in company_ids:
        if company_id == catalog_id:
            continue
        for mun in origin_muns:
            _ensure_municipality_copy(env, mun, company_id, mun_map, nbh_map)
    env.flush_all()
    return mun_map, nbh_map


def _mapped_or_self(old_id, company_id, mapping, cr, table):
    if not old_id:
        return None
    mapped = mapping.get((old_id, company_id))
    if mapped:
        return mapped
    cr.execute(
        f'SELECT company_id, name FROM {table} WHERE id = %s',
        (old_id,),
    )
    row = cr.fetchone()
    if not row:
        return None
    location_company_id, name = row
    if location_company_id == company_id:
        return old_id
    cr.execute(
        f'SELECT id FROM {table} WHERE company_id = %s AND name = %s ORDER BY id LIMIT 1',
        (company_id, name),
    )
    found = cr.fetchone()
    return found[0] if found else None


def _mapped_neighborhood(old_id, company_id, mun_id, mapping, cr):
    if not old_id:
        return None
    mapped = mapping.get((old_id, company_id))
    if mapped:
        return mapped
    cr.execute(
        """
        SELECT company_id, name, municipality_id
          FROM order_bridge_neighborhood
         WHERE id = %s
        """,
        (old_id,),
    )
    row = cr.fetchone()
    if not row:
        return None
    location_company_id, name, current_mun_id = row
    if location_company_id == company_id:
        return old_id
    target_mun_id = mun_id
    if not target_mun_id and current_mun_id:
        cr.execute(
            'SELECT name FROM order_bridge_municipality WHERE id = %s',
            (current_mun_id,),
        )
        mun_row = cr.fetchone()
        if mun_row:
            cr.execute(
                """
                SELECT id
                  FROM order_bridge_municipality
                 WHERE company_id = %s
                   AND name = %s
                 ORDER BY id
                 LIMIT 1
                """,
                (company_id, mun_row[0]),
            )
            found_mun = cr.fetchone()
            target_mun_id = found_mun[0] if found_mun else None
    if target_mun_id:
        cr.execute(
            """
            SELECT id
              FROM order_bridge_neighborhood
             WHERE municipality_id = %s
               AND name = %s
             ORDER BY id
             LIMIT 1
            """,
            (target_mun_id, name),
        )
        found = cr.fetchone()
        if found:
            return found[0]
    cr.execute(
        """
        SELECT id
          FROM order_bridge_neighborhood
         WHERE company_id = %s
           AND name = %s
         ORDER BY id
         LIMIT 1
        """,
        (company_id, name),
    )
    found = cr.fetchone()
    return found[0] if found else None


def _raise_unmapped(kind, record_id, old_id, company_id):
    message = (
        f'order_bridge: cannot remap {kind} {old_id} on record {record_id} '
        f'for company {company_id}'
    )
    raise RuntimeError(message)


def _remap_crossed_foreign_keys(env, catalog_id, mun_map, nbh_map):
    cr = env.cr
    if _table_exists(cr, 'order_bridge_partner_address'):
        cr.execute(
            """
            SELECT a.id, a.municipality_id, a.neighborhood_id,
                   COALESCE(p.company_id, %s),
                   m.company_id, n.company_id
              FROM order_bridge_partner_address a
              JOIN res_partner p ON p.id = a.partner_id
              LEFT JOIN order_bridge_municipality m ON m.id = a.municipality_id
              LEFT JOIN order_bridge_neighborhood n ON n.id = a.neighborhood_id
            """,
            (catalog_id,),
        )
        for addr_id, mun_id, nbh_id, owner_company_id, mun_company_id, nbh_company_id in cr.fetchall():
            if (
                (not mun_id or mun_company_id == owner_company_id)
                and (not nbh_id or nbh_company_id == owner_company_id)
            ):
                continue
            new_mun = _mapped_or_self(
                mun_id, owner_company_id, mun_map, cr, 'order_bridge_municipality'
            )
            if mun_id and not new_mun:
                _raise_unmapped('municipality', addr_id, mun_id, owner_company_id)
            new_nbh = _mapped_neighborhood(
                nbh_id, owner_company_id, new_mun, nbh_map, cr
            )
            if nbh_id and not new_nbh:
                _raise_unmapped('neighborhood', addr_id, nbh_id, owner_company_id)
            cr.execute(
                """
                UPDATE order_bridge_partner_address
                   SET municipality_id = COALESCE(%s, municipality_id),
                       neighborhood_id = COALESCE(%s, neighborhood_id)
                 WHERE id = %s
                """,
                (new_mun, new_nbh, addr_id),
            )

    if _table_exists(cr, 'order_bridge_order_address_snapshot'):
        cr.execute(
            """
            SELECT s.id, s.municipality_id, s.neighborhood_id,
                   COALESCE(o.company_id, %s),
                   m.company_id, n.company_id
              FROM order_bridge_order_address_snapshot s
              JOIN sale_order o ON o.id = s.sale_order_id
              LEFT JOIN order_bridge_municipality m ON m.id = s.municipality_id
              LEFT JOIN order_bridge_neighborhood n ON n.id = s.neighborhood_id
            """,
            (catalog_id,),
        )
        for snap_id, mun_id, nbh_id, owner_company_id, mun_company_id, nbh_company_id in cr.fetchall():
            if (
                (not mun_id or mun_company_id == owner_company_id)
                and (not nbh_id or nbh_company_id == owner_company_id)
            ):
                continue
            new_mun = _mapped_or_self(
                mun_id, owner_company_id, mun_map, cr, 'order_bridge_municipality'
            )
            if mun_id and not new_mun:
                _raise_unmapped('municipality', snap_id, mun_id, owner_company_id)
            new_nbh = _mapped_neighborhood(
                nbh_id, owner_company_id, new_mun, nbh_map, cr
            )
            if nbh_id and not new_nbh:
                _raise_unmapped('neighborhood', snap_id, nbh_id, owner_company_id)
            cr.execute(
                """
                UPDATE order_bridge_order_address_snapshot
                   SET municipality_id = %s,
                       neighborhood_id = %s
                 WHERE id = %s
                """,
                (
                    new_mun if mun_id else None,
                    new_nbh if nbh_id else None,
                    snap_id,
                ),
            )

    if _table_exists(cr, 'merchant_store_messaging_price'):
        cr.execute(
            """
            SELECT mp.id, mp.neighborhood_id,
                   COALESCE(m.company_id, %s),
                   n.company_id
              FROM merchant_store_messaging_price mp
              JOIN merchant_store_merchant m ON m.id = mp.merchant_id
              LEFT JOIN order_bridge_neighborhood n ON n.id = mp.neighborhood_id
            """,
            (catalog_id,),
        )
        for price_id, nbh_id, owner_company_id, nbh_company_id in cr.fetchall():
            if not nbh_id or nbh_company_id == owner_company_id:
                continue
            new_nbh = _mapped_neighborhood(
                nbh_id, owner_company_id, None, nbh_map, cr
            )
            if not new_nbh:
                _raise_unmapped('neighborhood', price_id, nbh_id, owner_company_id)
            cr.execute(
                """
                UPDATE merchant_store_messaging_price
                   SET neighborhood_id = %s
                 WHERE id = %s
                """,
                (new_nbh, price_id),
            )

    if _column_exists(cr, 'res_partner', 'order_bridge_municipality_id') and _table_exists(
        cr, 'order_bridge_partner_address'
    ):
        cr.execute(
            """
            UPDATE res_partner p
               SET order_bridge_municipality_id = a.municipality_id,
                   order_bridge_neighborhood_id = a.neighborhood_id
              FROM order_bridge_partner_address a
             WHERE a.partner_id = p.id
            """
        )


def _set_company_not_null(cr):
    cr.execute(
        'SELECT 1 FROM order_bridge_municipality WHERE company_id IS NULL LIMIT 1'
    )
    if cr.fetchone():
        message = 'order_bridge: municipality company_id still NULL after migration'
        raise RuntimeError(message)
    cr.execute(
        'ALTER TABLE order_bridge_municipality ALTER COLUMN company_id SET NOT NULL'
    )
    # Related stored company_id is computed after INSERT. A NOT NULL constraint
    # blocks neighborhood creation in the backend and the APK setup screens.
    if _column_exists(cr, 'order_bridge_neighborhood', 'company_id'):
        cr.execute(
            'ALTER TABLE order_bridge_neighborhood ALTER COLUMN company_id DROP NOT NULL'
        )


def _fill_empty_municipality_company(cr, catalog_id):
    if not catalog_id or not _column_exists(cr, 'order_bridge_municipality', 'company_id'):
        return
    cr.execute(
        """
        UPDATE order_bridge_municipality
           SET company_id = %s
         WHERE company_id IS NULL
        """,
        (catalog_id,),
    )


def migrate_municipalities_to_companies(env):
    """Keep origin catalog IDs on the APK company, copy to others, remap crossed FKs.

    Safe to call twice: without a snapshot or NULL ``company_id`` rows it only
    fills neighborhood ``company_id`` and does not copy or delete.
    """
    cr = env.cr
    if not _table_exists(cr, 'order_bridge_municipality'):
        return

    catalog_id = catalog_company_id(env)
    company_ids = _company_ids(cr)
    if not catalog_id or not company_ids:
        _logger.warning(
            'order_bridge: skip municipality company copy; no res.company rows'
        )
        return

    mun_ids, nbh_ids, from_snapshot = _load_origin_ids(cr)
    if mun_ids:
        _assign_origin_to_catalog(cr, mun_ids, catalog_id)
    else:
        _fill_empty_municipality_company(cr, catalog_id)
        _fill_neighborhood_company(cr)

    mun_map = {}
    nbh_map = {}
    if mun_ids:
        mun_map, nbh_map = _copy_origin_to_companies(
            env, mun_ids, catalog_id, company_ids
        )
        _remap_crossed_foreign_keys(env, catalog_id, mun_map, nbh_map)

    _fill_neighborhood_company(cr)
    env.flush_all()
    _set_company_not_null(cr)
    drop_origin_catalog_tables(cr)
    env.invalidate_all()
    _logger.info(
        'order_bridge municipality company copy: companies=%s origin_municipalities=%s '
        'origin_neighborhoods=%s snapshot=%s catalog_company=%s',
        len(company_ids),
        len(mun_ids),
        len(nbh_ids),
        from_snapshot,
        catalog_id,
    )


def _ensure_company_catalog_for_crossed_rows(env, catalog_id):
    """Copy municipalities referenced by another company's FKs, matching by name."""
    cr = env.cr
    Municipality = env['order_bridge.municipality'].sudo().with_context(active_test=False)
    mun_map = {}
    nbh_map = {}
    needed = []

    if _table_exists(cr, 'order_bridge_partner_address'):
        cr.execute(
            """
            SELECT DISTINCT a.municipality_id, COALESCE(p.company_id, %s)
              FROM order_bridge_partner_address a
              JOIN res_partner p ON p.id = a.partner_id
              JOIN order_bridge_municipality m ON m.id = a.municipality_id
             WHERE a.municipality_id IS NOT NULL
               AND m.company_id IS DISTINCT FROM COALESCE(p.company_id, %s)
            """,
            (catalog_id, catalog_id),
        )
        needed.extend(cr.fetchall())

    if _table_exists(cr, 'order_bridge_order_address_snapshot'):
        cr.execute(
            """
            SELECT DISTINCT s.municipality_id, COALESCE(o.company_id, %s)
              FROM order_bridge_order_address_snapshot s
              JOIN sale_order o ON o.id = s.sale_order_id
              JOIN order_bridge_municipality m ON m.id = s.municipality_id
             WHERE s.municipality_id IS NOT NULL
               AND m.company_id IS DISTINCT FROM COALESCE(o.company_id, %s)
            """,
            (catalog_id, catalog_id),
        )
        needed.extend(cr.fetchall())

    if _table_exists(cr, 'merchant_store_messaging_price'):
        cr.execute(
            """
            SELECT DISTINCT n.municipality_id, COALESCE(m.company_id, %s)
              FROM merchant_store_messaging_price mp
              JOIN merchant_store_merchant m ON m.id = mp.merchant_id
              JOIN order_bridge_neighborhood n ON n.id = mp.neighborhood_id
             WHERE n.company_id IS DISTINCT FROM COALESCE(m.company_id, %s)
            """,
            (catalog_id, catalog_id),
        )
        needed.extend(cr.fetchall())

    seen = set()
    for mun_id, company_id in needed:
        if not mun_id or not company_id or (mun_id, company_id) in seen:
            continue
        seen.add((mun_id, company_id))
        source_mun = Municipality.browse(mun_id).exists()
        if source_mun:
            _ensure_municipality_copy(env, source_mun, company_id, mun_map, nbh_map)
    env.flush_all()
    return mun_map, nbh_map


def repair_municipality_companies(env):
    """Idempotent repair for databases that already reached 19.0.1.14.0.

    With a single company this only fills ``company_id`` and remaps nothing.
    An empty catalog is left empty: deleted rows need a backup restore.
    """
    cr = env.cr
    if not _table_exists(cr, 'order_bridge_municipality'):
        return
    if not _column_exists(cr, 'order_bridge_municipality', 'company_id'):
        return

    catalog_id = catalog_company_id(env)
    company_ids = _company_ids(cr)
    if not catalog_id or not company_ids:
        _logger.warning(
            'order_bridge: skip municipality company repair; no res.company rows'
        )
        return

    cr.execute('SELECT COUNT(*) FROM order_bridge_municipality')
    mun_count = cr.fetchone()[0]
    cr.execute(
        "SELECT latest_version FROM ir_module_module WHERE name = 'order_bridge'"
    )
    version_row = cr.fetchone()
    installed_version = version_row[0] if version_row else ''
    if not mun_count:
        if installed_version and installed_version.startswith('19.0.1.14'):
            _logger.warning(
                'order_bridge: municipality catalog is empty after 19.0.1.14.0; '
                'restore a backup instead of recreating deleted rows'
            )
        _set_company_not_null(cr)
        drop_origin_catalog_tables(cr)
        return

    _fill_empty_municipality_company(cr, catalog_id)
    _fill_neighborhood_company(cr)

    if len(company_ids) > 1:
        mun_map, nbh_map = _ensure_company_catalog_for_crossed_rows(env, catalog_id)
        _fill_neighborhood_company(cr)
        _remap_crossed_foreign_keys(env, catalog_id, mun_map, nbh_map)

    _fill_neighborhood_company(cr)
    env.flush_all()
    _set_company_not_null(cr)
    drop_origin_catalog_tables(cr)
    env.invalidate_all()
    _logger.info(
        'order_bridge municipality company repair: companies=%s municipalities=%s '
        'catalog_company=%s',
        len(company_ids),
        mun_count,
        catalog_id,
    )
