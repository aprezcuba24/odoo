#!/bin/bash
# Railway / PaaS pre-deploy: init or upgrade the database, then exit.
# Runs in a separate container after the image build and before the new
# production container starts, so the previous deployment keeps serving HTTP.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Pre-deploy containers have an ephemeral filesystem and no volumes.
export ODOO_DATA_DIR="${ODOO_DATA_DIR:-${TMPDIR:-/tmp}/odoo-predeploy}"
mkdir -p "${ODOO_DATA_DIR}"

# Fail the deploy if the upgrade fails so the previous version keeps serving.
export ODOO_DB_PREPARE_FAIL_HARD=true

# shellcheck source=docker-db-prepare.sh
source "${SCRIPT_DIR}/docker-db-prepare.sh"

run_database_prepare
