"""PostgreSQL-backed Odoo HTTP session store for ephemeral PaaS filesystems."""

from __future__ import annotations

import json
import logging
import os
from urllib.parse import parse_qsl, urlparse

import psycopg2
from psycopg2.extras import Json

from odoo.http import (
    SESSION_LIFETIME,
    STORED_SESSION_BYTES,
    FilesystemSessionStore,
    Session,
    _session_identifier_re,
)

_logger = logging.getLogger(__name__)

TABLE_NAME = "odoo_http_session"

_CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
    sid VARCHAR(84) PRIMARY KEY,
    data JSONB NOT NULL,
    write_date TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""
_CREATE_PREFIX_INDEX_SQL = f"""
CREATE INDEX IF NOT EXISTS {TABLE_NAME}_sid_prefix_idx
    ON {TABLE_NAME} (LEFT(sid, {STORED_SESSION_BYTES}))
"""
_CREATE_WRITE_DATE_INDEX_SQL = f"""
CREATE INDEX IF NOT EXISTS {TABLE_NAME}_write_date_idx
    ON {TABLE_NAME} (write_date)
"""


def postgres_connect_kwargs():
    """Build psycopg2 connection kwargs from DATABASE_URL or PG* env vars."""
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        parsed = urlparse(database_url)
        kwargs = {
            "host": parsed.hostname or "localhost",
            "port": parsed.port or 5432,
            "dbname": (parsed.path or "/").lstrip("/") or "odoo",
            "user": parsed.username or "odoo",
            "password": parsed.password or "",
        }
        if parsed.query:
            params = dict(parse_qsl(parsed.query))
            if params.get("sslmode"):
                kwargs["sslmode"] = params["sslmode"]
        return kwargs
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "odoo"),
        "user": os.getenv("PGUSER", "odoo"),
        "password": os.getenv("PGPASSWORD", ""),
    }


class PostgresSessionStore(FilesystemSessionStore):
    """Persist Odoo 19 sessions in PostgreSQL so deploys keep users logged in."""

    def __init__(self, connect_kwargs=None, session_class=Session):
        super().__init__(path="/tmp", session_class=session_class, renew_missing=True)
        self._connect_kwargs = connect_kwargs or postgres_connect_kwargs()
        self._ensure_schema()

    def _connect(self):
        return psycopg2.connect(**self._connect_kwargs)

    def _ensure_schema(self):
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(_CREATE_TABLE_SQL)
                cur.execute(_CREATE_PREFIX_INDEX_SQL)
                cur.execute(_CREATE_WRITE_DATE_INDEX_SQL)
            conn.commit()

    def save(self, session):
        payload = json.loads(json.dumps(dict(session)))
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    INSERT INTO {TABLE_NAME} (sid, data, write_date)
                    VALUES (%s, %s, NOW())
                    ON CONFLICT (sid) DO UPDATE
                    SET data = EXCLUDED.data,
                        write_date = NOW()
                    """,
                    (session.sid, Json(payload)),
                )
            conn.commit()

    def delete(self, session):
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"DELETE FROM {TABLE_NAME} WHERE sid = %s",
                    (session.sid,),
                )
            conn.commit()

    def get(self, sid):
        if not self.is_valid_key(sid):
            return self.new()
        row = None
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT data FROM {TABLE_NAME} WHERE sid = %s",
                    (sid,),
                )
                row = cur.fetchone()
        if not row:
            _logger.debug("Could not load session from PostgreSQL. Use empty session.")
            if self.renew_missing:
                return self.new()
            return self.session_class({}, sid, False)
        data = row[0]
        if isinstance(data, str):
            data = json.loads(data)
        return self.session_class(data or {}, sid, False)

    def vacuum(self, max_lifetime=SESSION_LIFETIME):
        threshold_seconds = int(max_lifetime)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    DELETE FROM {TABLE_NAME}
                    WHERE write_date < NOW() - (%s * INTERVAL '1 second')
                    """,
                    (threshold_seconds,),
                )
            conn.commit()

    def get_missing_session_identifiers(self, identifiers):
        identifiers = set(identifiers)
        if not identifiers:
            return identifiers
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT DISTINCT LEFT(sid, %s)
                    FROM {TABLE_NAME}
                    WHERE LEFT(sid, %s) = ANY(%s)
                    """,
                    (STORED_SESSION_BYTES, STORED_SESSION_BYTES, list(identifiers)),
                )
                found = {row[0] for row in cur.fetchall()}
        return identifiers - found

    def delete_from_identifiers(self, identifiers: list):
        valid = []
        for identifier in identifiers:
            if not _session_identifier_re.match(identifier):
                msg = "Identifier format incorrect, did you pass in a string instead of a list?"
                raise ValueError(msg)
            valid.append(identifier)
        if not valid:
            return
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    DELETE FROM {TABLE_NAME}
                    WHERE LEFT(sid, %s) = ANY(%s)
                    """,
                    (STORED_SESSION_BYTES, valid),
                )
            conn.commit()


def session_store_from_env():
    """Return a PostgreSQL store when ODOO_SESSION_STORE=db, else None."""
    mode = (os.getenv("ODOO_SESSION_STORE") or "").strip().lower()
    if mode != "db":
        return None
    store = PostgresSessionStore()
    _logger.info("HTTP sessions stored in PostgreSQL table %s", TABLE_NAME)
    return store
