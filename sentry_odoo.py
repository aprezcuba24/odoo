"""Sentry initialization for Odoo (Gunicorn WSGI and odoo-bin)."""

from __future__ import annotations

import logging
import os
from urllib.parse import urlparse

_logger = logging.getLogger(__name__)
_initialized = False


def _env_float(name, default):
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        _logger.warning('Invalid %s=%r; using %s', name, raw, default)
        return default


def _gevent_socket_patched():
    try:
        from gevent.monkey import is_module_patched
    except ImportError:
        return False
    return bool(is_module_patched('socket'))


def _exception_type_names(event, hint):
    """Yield exception class names from a Sentry event / capture hint."""
    exc_info = (hint or {}).get('exc_info')
    if exc_info and exc_info[0] is not None:
        yield exc_info[0].__name__
        yield getattr(exc_info[0], '__qualname__', '')
    for item in ((event or {}).get('exception') or {}).get('values') or ():
        name = item.get('type')
        if name:
            yield name


def _request_path(event):
    url = ((event or {}).get('request') or {}).get('url') or ''
    if not url:
        return ''
    return urlparse(url).path.rstrip('/') or '/'


def before_send_drop_websocket_greenlet_exit(event, hint):
    """Drop GreenletExit from the bus WebSocket greenlet (expected on worker recycle).

    gevent kills long-lived /websocket greenlets with GreenletExit (a BaseException).
    That is a clean connection teardown, not an application failure.
    """
    if 'GreenletExit' not in set(_exception_type_names(event, hint)):
        return event
    if _request_path(event) != '/websocket':
        return event
    return None


def init_sentry():
    """Initialize the Sentry SDK when SENTRY_DSN is set. Safe to call multiple times."""
    global _initialized
    if _initialized:
        return

    dsn = (os.getenv('SENTRY_DSN') or '').strip()
    if not dsn:
        return

    import sentry_sdk

    integrations = []
    # Gunicorn gevent workers patch sockets before importing the app.
    # odoo-bin in local/dev usually does not; never force monkey-patch here.
    # sentry-sdk 3.x handles gevent natively; 2.x still exposes GeventIntegration.
    if _gevent_socket_patched():
        try:
            from sentry_sdk.integrations.gevent import GeventIntegration
        except ImportError:
            pass
        else:
            integrations.append(GeventIntegration())

    environment = (
        (os.getenv('SENTRY_ENVIRONMENT') or '').strip()
        or (os.getenv('RAILWAY_ENVIRONMENT_NAME') or '').strip()
        or 'development'
    )
    release = (
        (os.getenv('SENTRY_RELEASE') or '').strip()
        or (os.getenv('RAILWAY_GIT_COMMIT_SHA') or '').strip()
        or None
    )

    sentry_sdk.init(
        dsn=dsn,
        data_collection={
            'user_info': True,
        },
        traces_sample_rate=_env_float('SENTRY_TRACES_SAMPLE_RATE', 1.0),
        profile_session_sample_rate=_env_float(
            'SENTRY_PROFILE_SESSION_SAMPLE_RATE', 1.0
        ),
        profile_lifecycle='trace',
        environment=environment,
        release=release,
        integrations=integrations,
        before_send=before_send_drop_websocket_greenlet_exit,
    )
    _initialized = True
    _logger.info(
        'Sentry initialized (environment=%s release=%s gevent_patched=%s)',
        environment,
        release or '',
        _gevent_socket_patched(),
    )


def wrap_wsgi_app(app):
    """Wrap a WSGI app with Sentry request/error capture when the SDK is configured."""
    dsn = (os.getenv('SENTRY_DSN') or '').strip()
    if not dsn:
        return app

    from sentry_sdk.integrations.wsgi import SentryWsgiMiddleware

    return SentryWsgiMiddleware(app)
