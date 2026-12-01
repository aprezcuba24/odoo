#!/usr/bin/env python3
"""Relabel a single-company Odoo database from USD to CUP without changing IDs or amounts.

What ``--apply`` does, in one transaction:

1. Copies the company's current USD row into a new ``USD`` row (new id). This row
   takes over the countries whose currency is USD (United States, Puerto Rico, ...).
2. Moves the old CUP row (the one ``res.country`` Cuba points to) to ``XCU`` (inactive).
3. Renames the company's currency row (same id, all documents keep it) to ``CUP``
   with the CUP display data (ISO code, symbol, labels).
4. Repoints ``res_country`` rows: USD countries -> new USD row; Cuba -> company currency (now CUP).
5. Sets the company's country to Cuba (``res_partner.country_id`` of the company partner).

Default mode is a dry-run (read-only): it reports every blocker at once. Pass ``--apply``
to perform the change. Connection settings come from ``DATABASE_URL`` or the standard
``PGHOST`` / ``PGPORT`` / ``PGDATABASE`` / ``PGUSER`` / ``PGPASSWORD`` variables.
"""

import argparse
import os
import sys
from urllib.parse import urlparse, urlunparse

import psycopg2
from psycopg2 import sql

_CUP_CODE = 'CUP'
_USD_CODE = 'USD'
_TEMP_USD_CODE = 'TMP'  # varchar(3): temporary name for the new USD row during apply
_OLD_CUP_CODE = 'XCU'   # varchar(3): name given to the old CUP row
_CUBA_CODE = 'CU'
_SKIP_FK_TABLES = frozenset({'res_currency_rate', 'res_country'})


def _connect(database_override=None):
    db_url = os.environ.get('DATABASE_URL')
    if db_url:
        if database_override:
            parsed = urlparse(db_url)
            db_url = urlunparse(parsed._replace(path=f'/{database_override}'))
        return psycopg2.connect(db_url)
    return psycopg2.connect(
        host=os.environ.get('PGHOST', 'localhost'),
        port=int(os.environ.get('PGPORT', '5432')),
        database=database_override or os.environ.get('PGDATABASE', 'odoo'),
        user=os.environ.get('PGUSER', 'odoo'),
        password=os.environ.get('PGPASSWORD', ''),
    )


def _currency_id(cur, code):
    cur.execute('SELECT id FROM res_currency WHERE name = %s', (code,))
    row = cur.fetchone()
    return row[0] if row else None


def _fk_refs_to_currency(cur, currency_id):
    """Yield (table, column, count) for every FK to res_currency pointing at currency_id."""
    cur.execute(
        """
        SELECT c.relname, a.attname
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY (con.conkey)
        WHERE con.contype = 'f'
          AND con.confrelid = 'res_currency'::regclass
          AND n.nspname = 'public'
        ORDER BY c.relname, a.attname
        """
    )
    for table_name, column_name in cur.fetchall():
        query = sql.SQL('SELECT count(*) FROM public.{} WHERE {} = %s').format(
            sql.Identifier(table_name), sql.Identifier(column_name),
        )
        cur.execute(query, (currency_id,))
        hits = cur.fetchone()[0]
        if hits:
            yield table_name, column_name, hits


def _inspect(cur):
    blockers = []
    notes = []

    cur.execute(
        """
        SELECT c.id, c.name, c.currency_id, cur.name, c.partner_id, p.country_id
        FROM res_company c
        JOIN res_currency cur ON cur.id = c.currency_id
        JOIN res_partner p ON p.id = c.partner_id
        ORDER BY c.id
        """
    )
    companies = cur.fetchall()
    if len(companies) != 1:
        blockers.append(
            f'Se esperaba 1 compañía, se encontraron {len(companies)}.'
        )

    report = {
        'companies': companies,
        'company_id': None,
        'company_currency_id': None,
        'company_partner_id': None,
        'company_country_id': None,
        'cup_id': None,
        'cuba_id': None,
        'already_cup': False,
        'usd_country_ids': [],
        'cup_country_ids': [],
        'notes': notes,
        'blockers': blockers,
    }

    cur.execute('SELECT id FROM res_country WHERE code = %s', (_CUBA_CODE,))
    cuba_row = cur.fetchone()
    if not cuba_row:
        blockers.append(f'No existe el país con código {_CUBA_CODE}.')
    else:
        report['cuba_id'] = cuba_row[0]

    if len(companies) != 1:
        return report

    company_id, _, company_currency_id, company_currency_name, partner_id, country_id = companies[0]
    report.update(
        company_id=company_id,
        company_currency_id=company_currency_id,
        company_partner_id=partner_id,
        company_country_id=country_id,
    )

    if company_currency_name == _CUP_CODE:
        report['already_cup'] = True
        return report

    if company_currency_name != _USD_CODE:
        blockers.append(
            f'La moneda de la compañía es {company_currency_name!r}, se esperaba USD.'
        )
        return report

    cup_id = _currency_id(cur, _CUP_CODE)
    report['cup_id'] = cup_id
    if cup_id is None:
        blockers.append('No existe la moneda CUP en res_currency.')
    for code in (_OLD_CUP_CODE, _TEMP_USD_CODE):
        if _currency_id(cur, code) is not None:
            blockers.append(f'El código temporal {code} ya existe en res_currency.')

    cur.execute(
        """
        SELECT id, name, rate, company_id
        FROM res_currency_rate
        WHERE currency_id = %s AND rate IS DISTINCT FROM 1
        ORDER BY name
        """,
        (company_currency_id,),
    )
    for rid, rdate, rate, cid in cur.fetchall():
        blockers.append(
            f'La moneda de la compañía tiene una tasa distinta de 1: id={rid} fecha={rdate} rate={rate} company_id={cid}.'
        )

    if cup_id is not None:
        cur.execute('SELECT id FROM res_country WHERE currency_id = %s ORDER BY id', (cup_id,))
        report['cup_country_ids'] = [r[0] for r in cur.fetchall()]
        for table_name, column_name, hits in _fk_refs_to_currency(cur, cup_id):
            if table_name in _SKIP_FK_TABLES:
                continue
            blockers.append(
                f'CUP (id={cup_id}) está referenciado en {table_name}.{column_name} ({hits} fila(s)). '
                'Solo se reasigna automáticamente res_country.'
            )

    cur.execute('SELECT id FROM res_country WHERE currency_id = %s ORDER BY id', (company_currency_id,))
    report['usd_country_ids'] = [r[0] for r in cur.fetchall()]

    if report['cup_country_ids'] and report['cuba_id'] not in report['cup_country_ids']:
        notes.append(
            f'Hay países con CUP distintos de Cuba: {report["cup_country_ids"]}. Se reasignarán igualmente.'
        )

    if report['company_country_id'] != report['cuba_id'] and report['cuba_id'] is not None:
        notes.append(
            f'El país de la compañía pasará de id={report["company_country_id"]} a Cuba (id={report["cuba_id"]}).'
        )

    return report


def _apply(cur, report, symbol_before):
    company_id = report['company_currency_id']
    cup_id = report['cup_id']
    cuba_id = report['cuba_id']
    partner_id = report['company_partner_id']

    # 1. Copy the USD row (still USD) into a temporary row that becomes the new USD.
    cur.execute(
        """
        INSERT INTO res_currency (
            name, full_name, iso_numeric, symbol, position, rounding, decimal_places,
            active, currency_unit_label, currency_subunit_label,
            create_uid, create_date, write_uid, write_date
        )
        SELECT %s, full_name, iso_numeric, symbol, position, rounding, decimal_places,
               true, currency_unit_label, currency_subunit_label,
               create_uid, now(), write_uid, now()
        FROM res_currency
        WHERE id = %s
        RETURNING id
        """,
        (_TEMP_USD_CODE, company_id),
    )
    new_usd_id = cur.fetchone()[0]

    # 2. Move the old CUP row out of the way.
    cur.execute(
        'UPDATE res_currency SET name = %s, active = false WHERE id = %s',
        (_OLD_CUP_CODE, cup_id),
    )

    # 3. Turn the company's currency row into CUP, with the CUP display data.
    cur.execute(
        """
        UPDATE res_currency AS company_currency
        SET name = %s,
            iso_numeric = src.iso_numeric,
            full_name = src.full_name,
            symbol = src.symbol,
            "position" = src."position",
            currency_unit_label = src.currency_unit_label,
            currency_subunit_label = src.currency_subunit_label
        FROM res_currency AS src
        WHERE company_currency.id = %s AND src.id = %s
        """,
        (_CUP_CODE, company_id, cup_id),
    )

    # 4. The new row becomes USD.
    cur.execute('UPDATE res_currency SET name = %s WHERE id = %s', (_USD_CODE, new_usd_id))

    # 5. Countries that were USD move to the new USD row (must run before step 6).
    cur.execute(
        'UPDATE res_country SET currency_id = %s WHERE currency_id = %s',
        (new_usd_id, company_id),
    )

    # 6. Countries that pointed to the old CUP row (Cuba) point to the company currency, now CUP.
    cur.execute(
        'UPDATE res_country SET currency_id = %s WHERE currency_id = %s',
        (company_id, cup_id),
    )

    # 7. Company country -> Cuba.
    if partner_id is not None and cuba_id is not None:
        cur.execute(
            'UPDATE res_partner SET country_id = %s WHERE id = %s',
            (cuba_id, partner_id),
        )

    # 8. Optional symbol position.
    if symbol_before:
        cur.execute('UPDATE res_currency SET "position" = %s WHERE id = %s', ('before', company_id))

    return new_usd_id


def _print_report(report):
    for cid, cname, cur_id, cur_name, partner_id, country_id in report['companies']:
        print(f'Compañía: id={cid} name={cname!r} currency_id={cur_id} ({cur_name}) partner_id={partner_id} country_id={country_id}')
    if report['already_cup']:
        return
    if report['usd_country_ids']:
        print(f'Países en USD que pasarán a la nueva fila USD: {report["usd_country_ids"]}')
    if report['cup_country_ids']:
        print(f'Países en CUP que pasarán a la moneda de la compañía (CUP): {report["cup_country_ids"]}')
    for note in report['notes']:
        print(f'Nota: {note}')


def main():
    parser = argparse.ArgumentParser(
        description='Reetiqueta la moneda USD de la compañía a CUP sin cambiar IDs ni importes.',
    )
    parser.add_argument('--apply', action='store_true', help='Aplica el cambio en una transacción (por defecto solo dry-run).')
    parser.add_argument('--symbol-before', action='store_true', help="Deja el símbolo delante del importe (position='before').")
    parser.add_argument('-d', '--database', default=None, help='Nombre de la base de datos (sobreescribe DATABASE_URL / PGDATABASE).')
    args = parser.parse_args()

    conn = _connect(args.database)
    try:
        with conn.cursor() as cur:
            report = _inspect(cur)
            _print_report(report)

            if report['already_cup']:
                print('La moneda de la compañía ya es CUP. No hay nada que hacer.')
                conn.rollback()
                return 0

            if report['blockers']:
                print('\nBloqueos encontrados:')
                for item in report['blockers']:
                    print(f'  - {item}')
                conn.rollback()
                return 1

            if not args.apply:
                print('\nDry-run OK. Sin bloqueos. Ejecuta de nuevo con --apply para aplicar el cambio.')
                conn.rollback()
                return 0

            new_usd_id = _apply(cur, report, args.symbol_before)
            cur.execute(
                """
                SELECT id, name, full_name, iso_numeric, symbol, "position", active
                FROM res_currency
                WHERE id IN (%s, %s, %s)
                ORDER BY id
                """,
                (report['company_currency_id'], report['cup_id'], new_usd_id),
            )
            rows = cur.fetchall()
            conn.commit()

            print('\nCambio aplicado (COMMIT):')
            for row in rows:
                print(f'  - id={row[0]} name={row[1]} full_name={row[2]!r} iso={row[3]} symbol={row[4]!r} position={row[5]} active={row[6]}')
            print('\nReinicia el servicio de Odoo para limpiar la caché de monedas.')
            print('La nueva fila USD no tiene tasas; si usas conversión USD/CUP, carga la tasa.')
            return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main())
