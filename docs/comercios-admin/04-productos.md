# Punto 4: productos

Plan corto del ítem 4 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El responsable, ya autenticado con la clave `merchant_store_admin`, lista, crea, edita, desactiva y elimina productos de sus comercios. El personal de la tienda también puede desactivar y reactivar esos productos desde el formulario de Comercios.

## Alcance

- Interruptor `Activo` en el formulario de productos de Comercios, con la cinta «Archivado» y el filtro de archivados ya existentes.
- Resolución HTTP de `merchant_id`: implícito si la cuenta tiene un solo comercio; obligatorio si tiene varios; 404 si el comercio no está asignado, es de otra compañía o la cuenta no tiene comercios.
- Rutas ` /api/merchant_store/admin/` con Bearer de alcance admin: listar, crear, detalle, editar y eliminar `product.template`; lectura de UdM e impuestos de venta.
- El listado de administración incluye productos desactivados. No usa el dominio del catálogo de cliente.
- Campos de alta y edición: nombre, descripción, UdM, impuestos, imagen, `active` y `merchant_id` de un comercio asignado. En alta, `sale_ok=True` y `purchase_ok=False`.
- La respuesta puede mostrar `list_price` y moneda en solo lectura.
- `DELETE` hace `unlink`. Si el producto está en líneas de pedido, se rechaza. Desactivar sigue disponible.
- ACL mínimos de `group_merchant_store_api` sobre productos y lecturas auxiliares. Operaciones con el `env` del usuario autenticado.
- Tests HTTP de este punto, test de que el formulario expone el interruptor, versión de `merchant_store`.

## Fuera de este punto

Variantes y atributos (punto 5). Escritura de `list_price`, extra de variante y `price_currency_id` (punto 6). Pedidos (punto 7). OpenAPI de administración y prompt (punto 8). Pruebas de aislamiento globales (punto 9). Rutas de cliente, checkout, Tienda Apk, CRUD de comercios, stock y cambio de estado de pedido.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; prefijo, auth y grupo distintos de la API de cliente.
- Varios comercios por cuenta, con comercio implícito si solo hay uno. Un comercio no asignado responde 404.
- Solo productos de comercios asignados y de la misma `company_id`.
- Operaciones de negocio con el `env` del usuario autenticado, para que las `ir.rule` apliquen.
- Productos de comercio siguen fuera de Tienda Apk.
- Imágenes: `fields.Image` con adjunto, descubiertas por el hook S3 existente.
- Borrar un producto usado en pedidos se rechaza; desactivar (`active=False`) sigue disponible.
- Campos de producto: los del formulario actual de Comercios, incluida imagen. La escritura de precios queda para el punto 6; variantes, para el punto 5.
- Tenancy: la compañía sale del usuario. Si Comercios está apagado, 404.

## Comprobación

- El formulario de productos de Comercios muestra el interruptor Activo; desactivar y reactivar funciona; el filtro Archivados encuentra el producto apagado.
- Login + Bearer: listar, crear, editar, desactivar y eliminar un producto del comercio asignado.
- El listado incluye desactivados; el catálogo de cliente no los muestra.
- Un comercio: `merchant_id` omitido funciona. Varios: falta `merchant_id` → 400. Comercio ajeno o producto ajeno → 404.
- Producto usado en un pedido: `DELETE` rechazado; `PATCH active=false` funciona.
- Imagen en alta/edición; el producto sigue fuera de Tienda Apk.
- Bearer de dispositivo o sin clave: 401. Comercios apagado: 404.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreProduct'`
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiProducts'`
- `./own_modules/scripts/run_tests.sh merchant_store`
