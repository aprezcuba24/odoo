# Adaptar la app de administración de Comercios

Contrato OpenAPI 3.1 de la API de administración:

- `GET /merchant_store/static/openapi-admin.json` (o `GET /api/merchant_store/admin/openapi.json` con CORS)
- Fichero en el repo: `own_modules/merchant_store/docs/openapi-admin.json`

El OpenAPI de la app de compra (`GET /merchant_store/static/openapi.json`) es otro contrato. Esta app no lo usa.

## Autenticación

1. El personal de la tienda crea la cuenta del responsable en el backend de Odoo y le asigna uno o varios comercios. Esta API no da de alta responsables.
2. `POST /api/merchant_store/admin/login` con `{ "login": "...", "password": "..." }`.
3. La respuesta trae `access_token`, `token_type: "Bearer"`, `scope: "merchant_store_admin"` y `expires_at`.
4. Las llamadas siguientes llevan `Authorization: Bearer <access_token>`. La contraseña no viaja en cada petición.
5. El Bearer de dispositivo de la app de compra no sirve en estas rutas. Esta cuenta no entra a `/web`, `/json/2` ni XML-RPC.
6. Si Comercios está apagado en la compañía del usuario, las rutas responden `404` (`{"error": "not_found"}`). Sin clave o con clave inválida: `401`.

La compañía sale del usuario. El slug de Tienda Apk (`X-Company-Slug`) no autentica a este responsable.

## Comercio (`merchant_id`)

- Listar comercios asignados (incluye deshabilitados): `GET /api/merchant_store/admin/merchants` → `{ items: [{ id, name, active }], total }`. Una cuenta sin comercios recibe una lista vacía.
- Si la cuenta tiene un solo comercio asignado, activo o deshabilitado, se puede omitir `merchant_id` y el servidor usa ese.
- Si tiene varios, `merchant_id` es obligatorio. Si falta: `400`.
- Un comercio no asignado, de otra compañía, o un recurso de otro comercio: `404`.
- En listados y detalles, `merchant_id` va en query. En `POST /products` va en el cuerpo. En `PATCH`/`PUT` de producto, variantes y atributos, `merchant_id` va en query. El cuerpo de `PATCH` de producto puede llevar otro `merchant_id` asignado para reasignar el producto.
- El responsable puede gestionar productos, pedidos y dashboard de un comercio asignado aunque esté deshabilitado. El catálogo de cliente sigue ocultando ese comercio.
- Las `image_url` de productos de un comercio deshabilitado, o de productos inactivos o no vendibles, llevan `access_token`. Hay que usar esa URL tal cual para cargar la imagen.

## Productos

Prefijo: `/api/merchant_store/admin/`.

- Listar (incluye desactivados): `GET /products` (`limit`, `offset`, `search`, `merchant_id`) → `{ items, limit, offset, total, merchant_id }`.
- Crear: `POST /products` → `201`. Campos: `name` (obligatorio), `description_sale`, `uom_id`, `taxes_id`, `image_1920` (base64), `active`, `list_price`, `price_currency_id`, `merchant_id`.
- Detalle: `GET /products/{id}` incluye `attribute_lines` y `variants`.
- Editar o desactivar: `PATCH /products/{id}` (`active: false` saca el producto del catálogo de cliente).
- Eliminar: `DELETE /products/{id}`. Si el producto ya se usó en pedidos, responde `400`; desactívalo.
- Auxiliares: `GET /uoms`, `GET /currencies`, `GET /taxes`.
- Cada producto trae `list_price`, `price_currency_id`, `currency`, `image_url` e `image_thumbnail_url`.

## Variantes y precios

- Atributos compartidos: `GET /attributes`, `POST /attributes` (`name`, `display_type` opcional), `POST /attributes/{id}/values` (`name`, `html_color` opcional).
- Asignar atributos al producto: `PUT /products/{id}/attributes` con `{ "attribute_lines": [{ "attribute_id": ..., "value_ids": [...] }] }`. Odoo regenera las variantes.
- Listar variantes (incluye archivadas): `GET /products/{id}/variants`.
- Imagen de variante: `PATCH /products/{id}/variants/{variant_id}` con `{ "image_variant_1920": "<base64>" }`. El precio de la variante es de solo lectura.
- Extra por valor de atributo de la plantilla: `PATCH /products/{id}/attribute-values` con `{ "attribute_values": [{ "id": <ptav_id>, "price_extra": ... }] }`. El `lst_price` de cada variante queda `list_price` más la suma de extras.
- Tras un `PUT` de atributos, vuelve a poner los extras con ese `PATCH`.

## Pedidos

Solo lectura. No se cambia el estado ni se confirma.

- Listar: `GET /orders` (`limit`, `offset`, `store_state`, `merchant_id`).
- Detalle: `GET /orders/{id}` con líneas (`product_id`, `name`, `qty`, `price_unit`, `price_subtotal`, URLs de imagen).
- El JSON no incluye nombre, teléfono, email, dirección, GPS ni partner del cliente.
- Para la lista rápida del dashboard se puede reutilizar `GET /orders?limit=5`.

## Dashboard

- Resumen: `GET /dashboard` (`merchant_id`, `date_from`, `date_to`). Sin fechas usa el mes en curso. Incluye productos, pedidos por estado, pendientes actuales, ingresos y ticket medio por moneda, comparación con el periodo anterior y top 5 productos.
- Gráfica: `GET /dashboard/orders-timeseries` con el mismo rango. Devuelve un punto por día, con días vacíos en cero, cantidad de pedidos e ingresos por moneda.
- El rango máximo es 366 días. El JSON no incluye datos del cliente.
