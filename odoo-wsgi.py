# WSGI Handler configuration file for Gunicorn
#
# This file configures Odoo to run with Gunicorn in production on PaaS platforms.
# Adjust the settings below according to your environment.
#
# Usage:
#   $ gunicorn odoo-wsgi:application --pythonpath . -c gunicorn.conf.py

import os

from sentry_odoo import init_sentry, wrap_wsgi_app

# Initialize Sentry before importing Odoo so early failures are captured.
init_sentry()

from odoo.tools import config as conf

# ----------------------------------------------------------
# Common Configuration
# ----------------------------------------------------------


def _env_truthy(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ('1', 'true', 'yes', 'on')


# Configurar base de datos desde DATABASE_URL o variables de entorno PostgreSQL estándar
database_url = os.getenv('DATABASE_URL')
if database_url:
    from urllib.parse import urlparse
    import urllib.parse as up

    parsed = urlparse(database_url)
    conf['db_host'] = parsed.hostname or 'localhost'
    conf['db_port'] = parsed.port or 5432
    conf['db_user'] = parsed.username or 'odoo'
    conf['db_password'] = parsed.password or ''
    if parsed.query:
        params = dict(up.parse_qsl(parsed.query))
        if 'sslmode' in params:
            conf['db_sslmode'] = params['sslmode']
    conf['db_name'] = parsed.path.lstrip('/')
else:
    if os.getenv('PGHOST'):
        conf['db_host'] = os.getenv('PGHOST')
    if os.getenv('PGPORT'):
        conf['db_port'] = int(os.getenv('PGPORT'))
    if os.getenv('PGUSER'):
        conf['db_user'] = os.getenv('PGUSER')
    if os.getenv('PGPASSWORD'):
        conf['db_password'] = os.getenv('PGPASSWORD')
    if os.getenv('PGDATABASE'):
        conf['db_name'] = os.getenv('PGDATABASE')

if os.getenv('ODOO_LIST_DB') is not None:
    conf['list_db'] = _env_truthy('ODOO_LIST_DB')

if _env_truthy('ODOO_PROXY_MODE'):
    conf['proxy_mode'] = True

admin_passwd = os.getenv('DB_PASSWORD_ADMIN')
if admin_passwd:
    conf['admin_passwd'] = admin_passwd


def _listen_port():
    """Railway injects PORT; otherwise keep the historical 8069 bind."""
    port = (os.getenv('PORT') or '').strip()
    if port:
        return int(port)
    return int(os.getenv('GUNICORN_BIND', '0.0.0.0:8069').rsplit(':', 1)[-1])


# Configurar gevent_port al mismo puerto que http_port para websockets
# Esto es necesario porque Odoo verifica que los websockets vengan del puerto gevent_port
http_port = _listen_port()
conf['gevent_port'] = http_port
conf['http_port'] = http_port

# Ensure own_modules are on the addons path for Gunicorn.
# docker-entrypoint.sh exports ODOO_ADDONS_PATH; apply it explicitly before initialize().
addons_path_env = os.getenv('ODOO_ADDONS_PATH', '').strip()
if addons_path_env:
    conf['addons_path'] = addons_path_env

# ----------------------------------------------------------
# WSGI Application Wrapper para Gunicorn con gevent
# ----------------------------------------------------------

import logging

from odoo.http import root
from odoo_pg_session_store import session_store_from_env

_logger = logging.getLogger(__name__)

# Required for Gunicorn: load server-wide modules (web, …)
# so nodb routes (/web/health) work.
# See setup/odoo-wsgi.example.py — this is not automatic under Gunicorn.
root.initialize()

_db_session_store = session_store_from_env()
if _db_session_store is not None:
    # Shadow the cached_property so workers share sessions across deploys.
    root.session_store = _db_session_store

# gevent kills long-lived /websocket greenlets with GreenletExit; close the
# socket cleanly instead of leaving the connection half-open for Sentry.
from websocket_greenlet_exit import patch_websocket_serve_forever

patch_websocket_serve_forever()

_logger.info(
    'odoo-wsgi ready: db_name=%r proxy_mode=%s server_wide_modules=%s',
    conf.get('db_name') or '',
    conf.get('proxy_mode'),
    conf.get('server_wide_modules'),
)


class WebSocketMiddleware:
    """
    Middleware WSGI que asegura que el socket esté en el environ.
    Esto es un respaldo en caso de que el handler personalizado no funcione.
    """

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        # Asegurar que el socket esté en el environ
        # El handler personalizado debería haberlo añadido, pero esto es un respaldo
        if 'socket' not in environ:
            # Intentar obtener el socket del connection si está disponible
            # En algunos casos, el socket puede estar en el connection del servidor
            try:
                # El socket puede estar disponible a través del servidor
                if 'gunicorn.socket' in environ:
                    environ['socket'] = environ['gunicorn.socket']
                # O puede estar en el connection del request
                elif hasattr(environ.get('gunicorn.socket'), 'socket'):
                    environ['socket'] = environ['gunicorn.socket'].socket
            except Exception:
                # Si no podemos obtener el socket, continuar sin él
                # Esto causará un error en websockets, pero las requests HTTP funcionarán
                pass

        return self.app(environ, start_response)


# Crear la aplicación envuelta con el middleware
# El handler personalizado de Gunicorn (gunicorn_gevent_handler.py) debería
# añadir el socket al environ, pero el middleware actúa como respaldo
# Con preload_app=False, cada worker importa este módulo e inicializa su propia instancia
# SentryWsgiMiddleware must sit outside WebSocketMiddleware so HTTP requests open a span.
application = wrap_wsgi_app(WebSocketMiddleware(root))
