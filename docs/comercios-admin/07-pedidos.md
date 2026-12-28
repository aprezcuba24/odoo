# Punto 7: pedidos

Plan corto del ítem 7 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El responsable, autenticado con la clave `merchant_store_admin`, consulta los pedidos de sus comercios. Ve líneas, importes, mensajería y estado de tienda. No ve datos del cliente. No cambia el estado ni confirma.

## Alcance

- ACL de solo lectura para `group_merchant_store_api` sobre `sale.order` y `sale.order.line`. Sin escritura, creación ni borrado. Sin ACL de `res.partner` ni de la instantánea de dirección.
- Las `ir.rule` de pedido y línea del punto 2 se reutilizan.
- Rutas `/api/merchant_store/admin/` con Bearer de alcance admin, puerta de Comercios y resolución de `merchant_id` de los puntos anteriores:
  - `GET /orders`: listado paginado (`limit`/`offset`, default 50), filtro opcional `store_state`, orden `date_order desc, id desc`. Dominio: `merchant_id` del comercio resuelto.
  - `GET /orders/{id}`: detalle con líneas. Pedido de otro comercio, de Tienda Apk o inexistente: 404.
- Resumen sin PII: `id`, `name`, `merchant_id`, `merchant_name`, `client_checkout_id`, `order_bridge_order_id` (solo el id), `state`, `store_state`, `date_order`, `amount_untaxed`, `amount_tax`, `amount_total`, `messaging_fee`, `messaging_fee_negotiable`, `amount_total_with_messaging`, `currency`, `digital_payment`.
- Detalle: el resumen más líneas (`product_id`, `name`, `qty`, `price_unit`, `price_subtotal` e URLs de imagen si el producto es legible).
- El JSON no incluye `partner_id`, nombre, teléfono, email, dirección, GPS ni `delivery_address`.
- Operaciones con el `env` del usuario autenticado. El `DELETE` de producto deja de usar `sudo()` al buscar líneas de pedido.
- Esquemas Pydantic, tests HTTP `TestMerchantStoreApiOrders`, versión de `merchant_store`.

## Fuera de este punto

OpenAPI de administración y prompt (punto 8). Pruebas de aislamiento globales (punto 9). Cambiar estado, confirmar, stock, facturas, CRUD de comercios, tarifas de mensajería, rutas de cliente, checkout y Tienda Apk.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; prefijo, auth y grupo distintos de la API de cliente.
- Pedidos solo lectura y sin PII.
- Varios comercios por cuenta, con comercio implícito si solo hay uno. Un comercio no asignado responde 404.
- Solo pedidos de comercios asignados y de la misma `company_id`.
- Operaciones de negocio con el `env` del usuario autenticado, para que las `ir.rule` apliquen.
- Tenancy: la compañía sale del usuario. Si Comercios está apagado, 404.
- Listados paginados.

## Comprobación

- Login + Bearer: listar y ver un pedido del comercio asignado, con líneas e importes.
- El JSON no contiene partner, nombre, teléfono, email, dirección, GPS ni `delivery_address`.
- Un comercio: `merchant_id` omitido funciona. Varios: falta `merchant_id` → 400. Pedido o comercio ajenos → 404.
- `store_state` inválido → 400. Filtro válido recorta el listado.
- `POST`/`PATCH`/`DELETE` sobre pedidos no están expuestos.
- Producto usado en pedido: `DELETE` sigue rechazado, ahora sin `sudo()` de líneas.
- Bearer de dispositivo o sin clave: 401. Comercios apagado: 404.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiOrders'`
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiProducts'`
- `./own_modules/scripts/run_tests.sh merchant_store`
