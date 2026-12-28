# Punto 2: asignación y reglas

Plan corto del ítem 2 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El personal de la tienda asigna uno o varios comercios a cada responsable. Esas cuentas solo ven los comercios asignados. Las reglas dejan listos productos, variantes y pedidos para cuando esos modelos tengan ACL.

## Alcance

- Campo Many2many `merchant_store_merchant_ids` en `res.users` hacia `merchant_store.merchant`.
- El campo entra en `_API_USER_WRITE_FIELDS` para que el camino acotado con `sudo()` del alta de responsables pueda guardarlo.
- Restricción: los comercios asignados pertenecen a la misma `company_id` de la cuenta API. Un usuario que no es cuenta API no lleva comercios asignados. La asignación puede quedar vacía.
- Formulario de Responsables: selector de comercios con dominio de la compañía de la cuenta.
- `ir.rule` de grupo `group_merchant_store_api` (no globales) en comercio, `product.template`, `product.product`, `sale.order` y `sale.order.line`, filtrando por comercios asignados. Las reglas multi-compañía se mantienen.
- ACL de solo lectura de `merchant_store.merchant` para el grupo API.
- Lectura de `res.users` limitada al propio registro, y lectura de `res.company`, para que las reglas puedan evaluar `user.merchant_store_merchant_ids` y la compañía activa.
- Tests de asignación, rechazo entre compañías, aislamiento de la cuenta API, visibilidad intacta del personal, y dominio de las reglas de producto y pedido.
- Versión de `merchant_store` y registro de tests.

## Fuera de este punto

Login, clave `merchant_store_admin` y bloqueo de `/web`, JSON-2 y RPC (punto 3). Resolución de `merchant_id` en peticiones HTTP. ACL y CRUD de productos, variantes, precios y pedidos (puntos 4–7). OpenAPI y prompt (punto 8). Tarifas de mensajería, CRUD de comercios y rutas de cliente.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; se extiende `res.users` con los comercios asignados.
- Varios comercios por cuenta.
- Solo productos y pedidos de comercios asignados y de la misma `company_id`.
- Personal interno intacto: `group_merchant_store_user` y `group_merchant_store_manager` siguen viendo el backend de su compañía.
- Operaciones de negocio con el `env` del usuario autenticado, para que las `ir.rule` apliquen. Este punto deja las reglas listas; el `env` de la API llega con el login.

## Comprobación

- Tras actualizar `merchant_store`, el formulario de Responsables permite asignar comercios de la misma compañía.
- Una cuenta API con lectura de comercios solo ve los asignados.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiAssignment'`
- `./own_modules/scripts/run_tests.sh merchant_store`
