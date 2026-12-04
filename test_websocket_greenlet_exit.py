"""Unit tests for WebSocket GreenletExit handling (no database)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from greenlet import GreenletExit

from sentry_odoo import before_send_drop_websocket_greenlet_exit
from websocket_greenlet_exit import (
    cleanup_websocket_on_greenlet_exit,
    serve_forever_handling_greenlet_exit,
)


def _event(exc_type='GreenletExit', url='http://example.com/websocket'):
    return {
        'exception': {'values': [{'type': exc_type}]},
        'request': {'url': url},
    }


class TestBeforeSendDropWebsocketGreenletExit(unittest.TestCase):
    def test_drops_greenlet_exit_on_websocket(self):
        self.assertIsNone(
            before_send_drop_websocket_greenlet_exit(_event(), {})
        )

    def test_drops_when_hint_has_exc_info(self):
        event = {'request': {'url': 'https://host/websocket?db=x'}}
        hint = {'exc_info': (GreenletExit, GreenletExit(), None)}
        self.assertIsNone(before_send_drop_websocket_greenlet_exit(event, hint))

    def test_keeps_greenlet_exit_on_other_path(self):
        event = _event(url='http://example.com/web/health')
        self.assertIs(before_send_drop_websocket_greenlet_exit(event, {}), event)

    def test_keeps_other_exception_on_websocket(self):
        event = _event(exc_type='RuntimeError')
        self.assertIs(before_send_drop_websocket_greenlet_exit(event, {}), event)


class TestServeForeverGreenletExitCleanup(unittest.TestCase):
    def test_cleanup_calls_terminate(self):
        websocket = MagicMock()
        cleanup_websocket_on_greenlet_exit(websocket)
        websocket._terminate.assert_called_once_with()

    def test_cleanup_swallows_terminate_errors(self):
        websocket = MagicMock()
        websocket._terminate.side_effect = RuntimeError('boom')
        cleanup_websocket_on_greenlet_exit(websocket)
        websocket._terminate.assert_called_once_with()

    def test_wrapper_terminates_and_reraises_greenlet_exit(self):
        websocket = MagicMock()

        def original(cls, ws, db, httprequest, version):
            raise GreenletExit()

        with self.assertRaises(GreenletExit):
            serve_forever_handling_greenlet_exit(
                original, object, websocket, 'db', object(), '19.0-3'
            )
        websocket._terminate.assert_called_once_with()

    def test_wrapper_returns_original_result(self):
        websocket = MagicMock()

        def original(cls, ws, db, httprequest, version):
            return 'ok'

        self.assertEqual(
            serve_forever_handling_greenlet_exit(
                original, object, websocket, 'db', object(), '19.0-3'
            ),
            'ok',
        )
        websocket._terminate.assert_not_called()


if __name__ == '__main__':
    unittest.main()
