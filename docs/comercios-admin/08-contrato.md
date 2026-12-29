# Punto 8: contrato

Plan corto del ítem 8 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

La app externa necesita el contrato HTTP de administración (login, Bearer de alcance `merchant_store_admin`, catálogo y pedidos) publicado aparte, y un prompt para adaptarse. El OpenAPI de cliente (`GET /merchant_store/static/openapi.json`) se mantiene igual.

## Alcance

- Generar OpenAPI 3.1 de administración desde los modelos Pydantic de `schemas/admin.py`, sin importar `odoo-bin`. Extender `scripts/export_openapi.py` para escribir `docs/openapi-admin.json` y `static/openapi-admin.json`. El generador actual de cliente no cambia de rutas ni de `info`.
- Publicar el contrato de administración:
  - `GET /api/merchant_store/admin/openapi.json` (y `OPTIONS`) con CORS y `Cache-Control`, en el mismo estilo que `controllers/openapi.py`.
  - Fichero estático `/merchant_store/static/openapi-admin.json`.
- Documentar todas las rutas ya implementadas bajo `/api/merchant_store/admin/`:
  - `POST /login` (sin Bearer).
  - Productos: `GET`/`POST /products`, `GET`/`PATCH`/`DELETE /products/{id}`, `GET /uoms`, `GET /currencies`, `GET /taxes`.
  - Variantes: `GET`/`POST /attributes`, `POST /attributes/{id}/values`, `PUT /products/{id}/attributes`, `GET /products/{id}/variants`, `PATCH /products/{id}/variants/{variant_id}`, `PATCH /products/{id}/attribute-values`.
  - Pedidos: `GET /orders`, `GET /orders/{id}`.
- Security scheme `adminBearer` (`Authorization: Bearer` de alcance `merchant_store_admin`). El Bearer de dispositivo no autentica estas rutas.
- Query/body `merchant_id`: opcional si la cuenta tiene un solo comercio; obligatorio si tiene varios; comercio ajeno o inexistente → 404. En `PATCH`/`PUT` de producto, variantes y atributos, `merchant_id` va en query (el cuerpo de `PATCH` de producto puede llevar otro `merchant_id` para reasignar).
- Respuestas de error alineadas con el código: 400 (`ValidationErrorResponse` / `MessageErrorResponse`), 401 (`UnauthorizedErrorResponse`), 404 (`SimpleErrorResponse` si Comercios está apagado o el recurso no es visible). Alta de producto, atributo y valor: 201.
- Prompt corto [`prompt-app.md`](prompt-app.md): login, Bearer, resolución de `merchant_id`, CRUD de productos (incluidos desactivados), variantes, precios, pedidos sin PII, y que esta cuenta no usa las rutas de cliente ni `/json/2`.
- Test de paridad del OpenAPI de administración y de que el JSON de cliente no incluye rutas `/admin/`. Comprobar que `GET` del contrato de administración responde 200.
- Versión de `merchant_store` y registro de controlador y tests.

## Fuera de este punto

Pruebas de aislamiento globales (punto 9). Cambiar controladores de negocio, ACL, login o rutas de cliente. Logout o revocación por API. Alta de responsables por API. Cambiar estado de pedido, stock, CRUD de comercios.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; prefijo, auth, grupo y OpenAPI distintos de la API de cliente.
- El OpenAPI de cliente no se rompe; el de administración se publica aparte.
- Login + clave de alcance `merchant_store_admin`; REST propio, no JSON-2.
- Varios comercios por cuenta, con comercio implícito si solo hay uno.
- Pedidos solo lectura y sin PII.
- Tenancy: la compañía sale del usuario. Si Comercios está apagado, 404.

## Comprobación

- `python3 own_modules/merchant_store/scripts/export_openapi.py` genera cliente y administración; `docs/` y `static/` de cada par quedan idénticos.
- El JSON de cliente sigue sin rutas `/api/merchant_store/admin/`.
- `GET /api/merchant_store/admin/openapi.json` devuelve el contrato de administración.
- El prompt cita las URLs reales del contrato y el flujo login → Bearer → `merchant_id`.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreOpenapi'`
- `./own_modules/scripts/run_tests.sh merchant_store`
