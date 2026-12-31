#!/bin/bash
# Script de entrada para Docker o runtime PaaS (Railway, etc.)
# En producción Railway el upgrade corre en docker-predeploy.sh (ODOO_UPGRADE_ON_START=false).
# En un docker run local sin pre-deploy se mantiene el upgrade al arrancar.
set -e

# Resolve the directory that contains this script so paths work both in Docker
# (/app as WORKDIR) and in a runtime PaaS deployment (arbitrary working dir).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=docker-db-prepare.sh
source "${SCRIPT_DIR}/docker-db-prepare.sh"

upgrade_on_start() {
    case "$(printf '%s' "${ODOO_UPGRADE_ON_START:-true}" | tr '[:upper:]' '[:lower:]')" in
        false|0|no) return 1 ;;
        *) return 0 ;;
    esac
}

if upgrade_on_start; then
    if ! run_database_prepare; then
        print_error "Error preparando la base de datos. Abortando."
        exit 1
    fi
else
    print_info "ODOO_UPGRADE_ON_START=false: se omite init/upgrade al arrancar."
    print_info "La base debe haberse preparado antes con docker-predeploy.sh."
    if ! parse_database_url; then
        exit 1
    fi
fi

print_info "Iniciando Gunicorn..."

# Ejecutar Gunicorn (reemplaza el proceso actual)
# Usar odoo-wsgi:application que tiene la configuración correcta para websockets
# Los logs van a stdout/stderr para PaaS
exec gunicorn odoo-wsgi:application \
    --pythonpath "$SCRIPT_DIR" \
    --config "$SCRIPT_DIR/gunicorn.conf.py" \
    --access-logfile - \
    --error-logfile -
