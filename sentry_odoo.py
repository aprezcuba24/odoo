"""Sentry initialization for Odoo (Gunicorn WSGI and odoo-bin)."""

from __future__ import annotations

import logging
import os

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
