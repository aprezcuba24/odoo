"""Treat gevent GreenletExit on the Odoo bus WebSocket as a clean close."""

from __future__ import annotations

import logging

_logger = logging.getLogger(__name__)


def cleanup_websocket_on_greenlet_exit(websocket):
    """Close an open WebSocket after gevent kills its greenlet.

    ``_terminate`` is idempotent when the connection is already CLOSED.
    """
    try:
        websocket._terminate()
    except Exception:
        _logger.exception('Failed to terminate websocket after GreenletExit')


def serve_forever_handling_greenlet_exit(original, cls, websocket, db, httprequest, version):
    """Run ``_serve_forever`` and terminate the socket if gevent kills the greenlet."""
    from greenlet import GreenletExit

    try:
        return original(cls, websocket, db, httprequest, version)
    except GreenletExit:
        cleanup_websocket_on_greenlet_exit(websocket)
        raise


def patch_websocket_serve_forever():
    """Wrap ``WebsocketConnectionHandler._serve_forever`` after Odoo is initialized."""
    from odoo.addons.bus.websocket import WebsocketConnectionHandler

    original = WebsocketConnectionHandler._serve_forever.__func__

    @classmethod
    def _serve_forever(cls, websocket, db, httprequest, version):
        return serve_forever_handling_greenlet_exit(
            original, cls, websocket, db, httprequest, version
        )

    WebsocketConnectionHandler._serve_forever = _serve_forever
