# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Odoo 19.0 — a Python ERP/business-apps framework — deployed as a Docker container on [Railway](https://railway.com/), a PaaS with managed PostgreSQL. The deployment uses Gunicorn with gevent workers for WebSocket support. The Odoo core lives in `odoo/` and standard addons in `addons/`. Custom deployment logic is in the root-level Docker files.

## Development

### Local (devcontainer)

Open in VS Code and reopen in container. This spins up an Odoo app container + a local PostgreSQL 16 container (defined in `.devcontainer/docker-compose.yml`). Compose sets `ODOO_LIMIT_TIME_REAL=0` so slow asset generation + `fs_attachment` S3 uploads are not killed by Odoo’s default 120s per-request limit (which otherwise reloads the server and blanks the UI). Odoo runs directly (no Gunicorn):

```bash
python3 odoo-bin --dev=all
```

If running Odoo without that env, use `python3 odoo-bin --dev=all --limit-time-real=0` when remote attachment storage causes long `/web/assets/...` requests.

The devcontainer mounts the repo as a volume so edits are live.

### Running Odoo CLI directly

```bash
# Initialize a database
python3 odoo-bin db --db_host=HOST --db_port=5432 -r USER -w PASS init DBNAME --language=es_ES

# Update modules
python3 odoo-bin -d DBNAME -u base --stop-after-init --no-http

# Start with developer mode
python3 odoo-bin --dev=all
```

### Linting

```bash
ruff check .
ruff format .
```

Configuration is in `ruff.toml`. Import order follows Odoo conventions: `future → stdlib → third-party → odoo → odoo.addons`.

## Production deployment

This project is configured for deployment on [Railway](https://railway.com/) as a **Docker** web service. See the **Deploy on Railway (Docker)** section in `README.md` and [Railway documentation](https://docs.railway.com/) for platform details.

### Quick deploy

1. Push code to GitHub (or another Git provider Railway supports)
2. Open [Railway Dashboard](https://railway.com/dashboard) and create a **New Project**
3. Add **PostgreSQL** and link `DATABASE_URL` to the Odoo service
4. Deploy from this repo (root `Dockerfile`), expose **port `8069`**
5. Add the environment variables below
6. Deploy

### Environment variables

Required:
- `DATABASE_URL`: Full PostgreSQL connection string (from Railway Postgres or your provider)
- `DB_PASSWORD_ADMIN`: Master password for Odoo database management
- `DB_LANGUAGE`: Default language (e.g., `es_ES`)
- `DB_USERNAME`: Default admin username (e.g., `admin`)
- `DB_WITH_DEMO`: `true`/`false` — install demo data

Optional (deploy / Gunicorn):
- `SKIP_DB_UPGRADE`: Set `true` to skip `odoo-bin -u base` (emergency; run upgrade manually with enough RAM)
- `ODOO_UPGRADE_ON_START`: Set `false` on Railway so Gunicorn starts immediately; the upgrade runs in the pre-deploy command
- `ODOO_SESSION_STORE`: `db` persists HTTP sessions in PostgreSQL (Docker image default)
- `GUNICORN_WORKERS`: Number of workers (default: **2** in Docker; use `1` on very small instances)
- `GUNICORN_TIMEOUT`: Request timeout in seconds (default: 600)
- `GUNICORN_KEEPALIVE`: Keep-alive timeout (default: 75)

## Architecture of deployment files

| File | Purpose |
|------|---------|
| `Dockerfile` | Production Docker image. Builds Python 3.12 slim image with wkhtmltopdf, installs dependencies, creates `odoo` user. Used by Railway to build the container. |
| `docker-predeploy.sh` | Railway pre-deploy command. Initializes or upgrades the database after the image build and before the new container takes traffic. |
| `docker-db-prepare.sh` | Shared init/upgrade/prepare logic sourced by pre-deploy and by the entrypoint. |
| `docker-entrypoint.sh` | Container start. If `ODOO_UPGRADE_ON_START=false`, only launches Gunicorn. Otherwise runs the same DB prepare as pre-deploy, then `exec`s Gunicorn. |
| `odoo-wsgi.py` | WSGI application. Parses `DATABASE_URL` into Odoo config, sets `gevent_port = http_port` (required for WebSocket auth), optionally stores sessions in PostgreSQL, wraps `odoo.http.root` with `WebSocketMiddleware`. |
| `odoo_pg_session_store.py` | PostgreSQL session store used when `ODOO_SESSION_STORE=db`. |
| `gunicorn.conf.py` | Gunicorn configuration. All settings read from env vars. Uses `GeventWorkerWithSocket` worker class by default. Sets `preload_app=False` (required with gevent + WebSockets). Uses `/tmp` for pidfile and worker temp for PaaS compatibility. |
| `gunicorn_gevent_handler.py` | Custom gevent Gunicorn worker (`GeventWorkerWithSocket`) and handler (`GeventWSGIHandler`). Injects the raw TCP socket into `environ['socket']` so Odoo can take over the connection for WebSocket upgrades. Suppresses expected `EBADF` errors after upgrade. |
| `.env.example` | Environment variable templates (including values useful for local dev and Railway). |
| `README.md` | Includes **Deploy on Railway (Docker)** steps and `ODOO_ADDONS_PATH` notes. |
| `docs/RAILWAY.md` | Focused Railway deployment reference for this repository. |
| `SEENODE_DEPLOYMENT.md` | Legacy step-by-step guide for Seenode; Railway flow is documented in `README.md`. |

## WebSocket notes

Odoo's WebSocket endpoint (`/websocket`) requires:
1. Gunicorn worker class must be `gevent` (specifically `GeventWorkerWithSocket` here).
2. `gevent_port` in Odoo config must equal the HTTP port (set in `odoo-wsgi.py`).
3. `preload_app` must be `False`.
4. Railway’s edge/proxy supports WebSockets automatically for HTTP services.

The custom handler in `gunicorn_gevent_handler.py` exists specifically to solve the socket-handoff problem: after Odoo responds `101 Switching Protocols`, it takes over the raw socket. Gunicorn then sees `EBADF` when it tries to read the next request — this is expected and suppressed.

## Notes

- **Filestore / disks**: By default the service filesystem is ephemeral. Use database attachment storage (default), [Railway volumes](https://docs.railway.com/guides/volumes) if needed, or external S3-compatible storage for a durable filestore.
- **Deploys**: Railway redeploys on git push. Set Pre-deploy Command `/app/docker-predeploy.sh`, healthcheck `/web/health`, and `ODOO_UPGRADE_ON_START=false` so the live container keeps serving while modules upgrade.
- **Database upgrades**: Pre-deploy runs `odoo-bin -u base,order_bridge`. This takes 2-3 minutes. A local `docker run` without `ODOO_UPGRADE_ON_START=false` still upgrades on container start.
- **Health checks**: Railway must use HTTP healthcheck `/web/health`. The Dockerfile `HEALTHCHECK` is for local Docker only and no longer waits for the module upgrade.
- **Sessions**: `ODOO_SESSION_STORE=db` keeps users logged in across deploys. Do not use a Railway volume for sessions.
- **Logs**: All logs go to stdout/stderr and appear in the Railway dashboard. No file-based logging in production.
- **Multi-company** (separate Railway project): one PostgreSQL DB, many `res.company`; self-service via `company_onboarding`; API uses `company_slug` / `X-Company-Slug`. See `docs/RAILWAY_MULTI_COMPANY_CHECKLIST.md`. Do not enable on single-tenant production.
- **Images in S3 (`fs_attachment`)**: All user-facing images (products, variants, logos, banners, profiles, and any new model with media) **must be stored in S3** via `fs.storage` (`s3_order_bridge_banners`, managed by `own_modules/order_bridge/hooks.py`). When adding or modifying image fields:
  1. Use `fields.Image` (with `attachment=True`, the default) or `fields.Binary(attachment=True)` with a media-like name (`image`, `logo`, `avatar`, `icon`, `banner`, `photo`, `picture`, `cover`, `favicon`). Never store images inline (`attachment=False`).
  2. Verify the field is discovered by `order_bridge.hooks._discover_image_attachment_field_xmlids(env)` so `provision_media_fs_storage(env)` routes it to S3.
  3. If the model belongs to `merchant_store` or another module with its own S3 prefix, update `own_modules/merchant_store/models/fs_attachment_hook.py` (`_merchant_fs_subdir`).
  4. Run `./own_modules/scripts/run_tests.sh order_bridge merchant_store --tags '/order_bridge:TestOrderBridgeS3Hooks,/merchant_store:TestMerchantStore'` and add a test for new image fields or paths.
