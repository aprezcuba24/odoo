# Punto 6: precios

Plan corto del ítem 6 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El responsable, ya autenticado con la clave `merchant_store_admin`, fija el precio de venta y la moneda de los productos de sus comercios, y el extra de cada valor de atributo. El catálogo de cliente muestra esos precios.

## Alcance

- `list_price` y `price_currency_id` escribibles en `POST` y `PATCH` de `/api/merchant_store/admin/products`. Si se omiten en el alta, Odoo deja el precio por defecto y la moneda de la compañía.
- Respuestas de producto incluyen `price_currency_id` además de `list_price` y `currency`.
- `GET /api/merchant_store/admin/currencies`: monedas activas (`id`, `name`, `symbol`), igual que UdM e impuestos. Moneda inexistente o inactiva: 400.
- El detalle de producto y las líneas de atributo exponen cada valor de plantilla (`product.template.attribute.value`) con su `id`, `value_id` y `price_extra`.
- `PATCH /api/merchant_store/admin/products/{id}/attribute-values`: cuerpo con lista `{id, price_extra}`. Escribe `price_extra` en esos PTAV del producto. Un PTAV de otro producto o de un comercio ajeno: 404. Odoo recalcula `price_extra` y `lst_price` de cada variante.
- Las variantes siguen mostrando `lst_price` y `price_extra` calculados. `PATCH` de variante sigue limitado a la imagen.
- `list_price` no negativo. `price_extra` admite el mismo rango que Odoo, incluido negativo.
- Operaciones con el `env` del usuario autenticado. ACL de PTAV y de `res.currency` ya existen.
- Esquemas Pydantic, tests HTTP `TestMerchantStoreApiPrices`, versión de `merchant_store`.

## Fuera de este punto

Pedidos (punto 7). OpenAPI de administración y prompt (punto 8). Pruebas de aislamiento globales (punto 9). Escribir `lst_price` o `price_extra` en la variante. Tarifas, costo, stock, exclusiones de combinación, rutas de cliente, checkout y Tienda Apk.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; prefijo, auth y grupo distintos de la API de cliente.
- Precios: `list_price` de plantilla, extra de variante y `price_currency_id`. El extra se guarda en el valor de atributo de la plantilla, como el botón Configurar del formulario de Comercios.
- Varios comercios por cuenta, con comercio implícito si solo hay uno. Un comercio no asignado responde 404.
- Solo productos de comercios asignados y de la misma `company_id`.
- Operaciones de negocio con el `env` del usuario autenticado, para que las `ir.rule` apliquen.
- Campos de producto: los del formulario actual de Comercios.
- Tenancy: la compañía sale del usuario. Si Comercios está apagado, 404.
- `PUT` de atributos del punto 5 recrea las líneas; los extras se vuelven a poner después con el `PATCH` de este punto.

## Comprobación

- Login + Bearer: crear o editar un producto con `list_price` y `price_currency_id`; listar monedas; asignar atributos; poner extras; las variantes muestran `lst_price = list_price + suma de extras`.
- El catálogo de cliente muestra el nuevo `lst_price` y la moneda.
- Un comercio: `merchant_id` omitido funciona. Varios: falta `merchant_id` → 400. Producto, PTAV o comercio ajenos → 404.
- Moneda inválida o `list_price` negativo: 400.
- Bearer de dispositivo o sin clave: 401. Comercios apagado: 404.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiPrices'`
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiProducts'`
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiVariants'`
- `./own_modules/scripts/run_tests.sh merchant_store`
