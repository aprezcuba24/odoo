# Adaptar la app a Comercios (`merchant_store`)

> Para precios multi-moneda (catálogo con `currency`, pago `offline` por moneda y pago `gateway` unificado), ver también [`docs/monedas/prompt-app.md`](../monedas/prompt-app.md).

Contrato OpenAPI 3.1 de la API nueva:

- `GET /merchant_store/static/openapi.json` (o `GET /api/merchant_store/openapi.json` con CORS)
- Fichero en el repo: `own_modules/merchant_store/docs/openapi.json`

## Autenticación y compañía

- **Catálogo público** (comerciantes y productos): mismo patrón que `GET /api/order_bridge/products`. El Bearer es opcional. Sin dispositivo, la compañía se resuelve con `X-Company-Slug`, `company_slug`, subdominio (multi-compañía) o la única compañía / `base.main_company` en single-tenant. Con Bearer válido, se usa la compañía del dispositivo (o la del contacto).
- **Checkout, precios de mensajería, órdenes y compras**: usan el mismo header `Authorization: Bearer <device_key>` que Tienda Apk (`order_bridge`). Ahí la compañía es la del dispositivo.
- Si Comercios está apagado para esa compañía, las rutas responden `404` (`{"error": "not_found"}`).

## Comerciantes y catálogo

- Listado de comerciantes activos: `GET /api/merchant_store/merchants` → `{ items, total }` (`id`, `name`, `description`, `logo_url`, `logo_thumbnail_url`). No requiere autenticación.
- Ficha de un comerciante: `GET /api/merchant_store/merchants/{merchant_id}`. No requiere autenticación.
- Productos de comerciantes: `GET /api/merchant_store/products` (soporta `limit`, `offset`, `merchant_id`, `search`) y `GET /api/merchant_store/products/{product_id}`. No requieren autenticación (igual que el catálogo de Tienda Apk).
- Cada producto trae `merchant_id`. Los `product_id` de Comercios y los de Tienda Apk (`GET /api/order_bridge/products`) pertenecen a catálogos distintos y no se pueden mezclar en el mismo endpoint.

## Variantes de producto (propios y comercios)

Tanto `GET /api/order_bridge/products` como `GET /api/merchant_store/products` (y sus respectivos detalles `.../products/{id}`) devuelven **una fila por producto (plantilla)** con:

- `has_variants`: `true` cuando hay 2 o más variantes vendibles (en productos propios solo cuentan las variantes con stock disponible).
- `attributes`: `[{ id, name, values: [{ id, name }] }]` con las opciones seleccionables (p. ej. Color, Talla).
- `variants`: `[{ id, list_price, attribute_value_ids, image_url, image_thumbnail_url }]`.
- Cuando `has_variants` es `true`, la app muestra el selector de atributos, busca en `variants` la combinación cuyos `attribute_value_ids` coinciden con los valores elegidos (actualizando precio e imagen) y envía ese `variant.id` como `product_id` en `POST /api/order_bridge/orders` o `POST /api/merchant_store/checkouts`.
- Cuando `has_variants` es `false`, `attributes` y `variants` vienen vacíos y se usa directamente el `id` del producto.

## Carrito mixto (dos llamadas)

Separa las líneas del carrito según su origen antes de confirmar:

1. **Productos propios** (de `GET /api/order_bridge/products`): envíalos a `POST /api/order_bridge/orders` como hoy. Si no hay líneas propias, no hagas esta llamada.
2. **Productos de comerciantes** (de `GET /api/merchant_store/products`): envíalos a `POST /api/merchant_store/checkouts` con:
   - `client_checkout_id`: UUID generado en la app para este checkout. Reutiliza el mismo valor en reintentos para mantener idempotencia (el servidor devuelve las subórdenes ya creadas sin duplicarlas).
   - `lines`: `[{ "product_id": ..., "qty": ... }]`. El backend parte el carrito en una suborden por comerciante.
   - `order_bridge_order_id` (opcional): si se creó el pedido propio en el paso 1, pasa aquí su `id`. Si solo hay productos de comerciantes, omítelo o manda `null`.

Si no hay líneas de comerciantes, no llames a `/api/merchant_store/checkouts`.

## Precio de mensajería por barrio

- Antes de confirmar el carrito, consulta el costo de mensajería según el `neighborhood_id` de la dirección del cliente (IDs del catálogo de municipios y barrios de esa compañía):
  - Todos los comerciantes activos de la compañía: `GET /api/merchant_store/messaging-prices?neighborhood_id={id}` → `{ neighborhood_id, currency, items: [{ merchant_id, amount, currency }] }`.
  - Un comerciante concreto: `GET /api/merchant_store/merchants/{merchant_id}/messaging-price?neighborhood_id={id}` → `{ merchant_id, neighborhood_id, amount, currency }`.
- Si un comerciante no tiene tarifa configurada para ese barrio, `amount` es `0`.
- El cobro real se congela en el servidor al crear el checkout usando el barrio guardado en la dirección del cliente (el cuerpo de `POST /api/merchant_store/checkouts` no envía el importe).
- Cada suborden (`MerchantOrderSummary` en checkout, `/orders`, `/orders/{id}` y `/purchases`) incluye `messaging_fee` aparte de `amount_total` (que solo suma los productos). La app muestra `messaging_fee` y suma `amount_total + messaging_fee` para el total a pagar.

## Historial de órdenes

- **Historial unificado**: `GET /api/merchant_store/purchases` (soporta `limit` y `offset`). Si responde `404` porque Comercios está apagado en esa compañía, usa `GET /api/order_bridge/orders`.
  - Devuelve una lista plana ordenada por `date_order` descendente: cada fila es una orden independiente (tanto las de Tienda Apk como las de comercios), sin subórdenes anidadas.
  - Cada ítem trae `source` y `order`:
    - `source: "store"` → `order` es el resumen de Tienda Apk (`SaleOrderSummary`). Abre su detalle con `GET /api/order_bridge/orders/{id}`.
    - `source: "merchant"` → `order` es el resumen de comercio (`MerchantOrderSummary`, con `merchant_id` y `merchant_name`). Abre su detalle con `GET /api/merchant_store/orders/{id}`.
  - En ambos casos, la dirección del cliente congelada al comprar está en `order.delivery_address` (`null` si el cliente no tenía dirección al crear la orden).
- **Listado solo de órdenes de comercios**: `GET /api/merchant_store/orders` (filtro opcional `store_state`) y detalle `GET /api/merchant_store/orders/{order_id}`. También incluyen `merchant_id`, `merchant_name` y `delivery_address`.
- Cada orden de comercio tiene su propio `store_state`: `reviewing` → `negotiating` → `ready_for_delivery` → `delivered` / `canceled`, independiente del pedido propio de Tienda Apk.
- Las rutas de `/api/order_bridge/orders` permanecen sin cambios para las apps que no usan Comercios.
