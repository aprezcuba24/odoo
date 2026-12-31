"""Unit tests for the PostgreSQL HTTP session store (needs Postgres)."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import psycopg2

from odoo.http import STORED_SESSION_BYTES, Session
from odoo_pg_session_store import (
    TABLE_NAME,
    PostgresSessionStore,
    postgres_connect_kwargs,
)


def _test_connect_kwargs():
    """Prefer discrete PG* vars so a dummy DATABASE_URL in .env does not hide local Postgres."""
    if os.getenv("PGHOST"):
        return {
            "host": os.getenv("PGHOST", "localhost"),
            "port": int(os.getenv("PGPORT", "5432")),
            "dbname": os.getenv("PGDATABASE", "odoo"),
            "user": os.getenv("PGUSER", "odoo"),
            "password": os.getenv("PGPASSWORD", ""),
        }
    kwargs = postgres_connect_kwargs()
    if kwargs.get("host") in (None, "localhost", "your-db-host"):
        kwargs["host"] = "localhost"
        kwargs["user"] = os.getenv("PGUSER", "odoo")
        kwargs["password"] = os.getenv("PGPASSWORD", "odoo")
        kwargs["dbname"] = os.getenv("PGDATABASE", "odoo")
        kwargs.pop("sslmode", None)
    return kwargs


def _postgres_available():
    try:
        conn = psycopg2.connect(**_test_connect_kwargs())
    except (psycopg2.Error, OSError, ValueError):
        return False
    conn.close()
    return True


@unittest.skipUnless(
    _postgres_available(), "PostgreSQL is required for session store tests",
)
class TestPostgresSessionStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.connect_kwargs = _test_connect_kwargs()
        cls.store = PostgresSessionStore(connect_kwargs=cls.connect_kwargs)

    def setUp(self):
        self._sids = []

    def tearDown(self):
        for sid in self._sids:
            session = Session({}, sid)
            self.store.delete(session)

    def _new_saved_session(self, data=None):
        session = self.store.new()
        if data:
            session.update(data)
        self.store.save(session)
        self._sids.append(session.sid)
        return session

    def test_save_and_get_roundtrip(self):
        session = self._new_saved_session({"uid": 7, "login": "admin", "db": "odoo"})
        loaded = self.store.get(session.sid)
        self.assertEqual(loaded.sid, session.sid)
        self.assertEqual(loaded["uid"], 7)
        self.assertEqual(loaded["login"], "admin")
        self.assertFalse(loaded.is_new)

    def test_new_store_instance_reads_same_session(self):
        session = self._new_saved_session({"uid": 3, "login": "demo"})
        other = PostgresSessionStore(connect_kwargs=self.connect_kwargs)
        loaded = other.get(session.sid)
        self.assertEqual(loaded["uid"], 3)
        self.assertEqual(loaded["login"], "demo")

    def test_delete_removes_session(self):
        session = self._new_saved_session({"uid": 1})
        self.store.delete(session)
        loaded = self.store.get(session.sid)
        self.assertTrue(loaded.is_new)
        self.assertNotEqual(loaded.sid, session.sid)

    def test_hard_rotate_replaces_sid(self):
        session = self._new_saved_session({"create_time": 1})
        old_sid = session.sid
        self.store.rotate(session, env=None, soft=False)
        self._sids.append(session.sid)
        self.assertNotEqual(session.sid, old_sid)
        self.assertTrue(self.store.get(old_sid).is_new)
        loaded = self.store.get(session.sid)
        self.assertFalse(loaded.is_new)
        self.assertEqual(loaded.sid, session.sid)

    def test_soft_rotate_keeps_static_prefix(self):
        session = self._new_saved_session({"uid": None, "create_time": 1})
        old_sid = session.sid
        self.store.rotate(session, env=None, soft=True)
        self._sids.append(session.sid)
        self.assertEqual(
            session.sid[:STORED_SESSION_BYTES], old_sid[:STORED_SESSION_BYTES],
        )
        self.assertNotEqual(session.sid, old_sid)
        previous = self.store.get(old_sid)
        self.assertEqual(previous.get("next_sid"), session.sid)

    def test_delete_from_identifiers(self):
        session = self._new_saved_session({"uid": 9})
        identifier = session.sid[:STORED_SESSION_BYTES]
        self.store.delete_from_identifiers([identifier])
        self.assertTrue(self.store.get(session.sid).is_new)
        self.assertEqual(
            self.store.get_missing_session_identifiers([identifier]), {identifier},
        )

    def test_vacuum_deletes_expired_rows(self):
        session = self._new_saved_session({"uid": 4})
        conn = psycopg2.connect(**self.connect_kwargs)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE {TABLE_NAME} SET write_date = NOW() - INTERVAL '8 days' WHERE sid = %s",
                    (session.sid,),
                )
            conn.commit()
        finally:
            conn.close()
        self.store.vacuum()
        self.assertTrue(self.store.get(session.sid).is_new)


class TestPostgresConnectKwargs(unittest.TestCase):
    def test_parses_database_url(self):
        env = {
            "DATABASE_URL": "postgresql://odoo:secret@db.internal:5433/prod?sslmode=require",
        }
        with patch.dict(os.environ, env, clear=False):
            kwargs = postgres_connect_kwargs()
        self.assertEqual(kwargs["host"], "db.internal")
        self.assertEqual(kwargs["port"], 5433)
        self.assertEqual(kwargs["dbname"], "prod")
        self.assertEqual(kwargs["user"], "odoo")
        self.assertEqual(kwargs["password"], "secret")
        self.assertEqual(kwargs["sslmode"], "require")
