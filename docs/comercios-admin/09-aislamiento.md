# Punto 9: pruebas de aislamiento

Plan corto del ítem 9 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El responsable entra con usuario y contraseña, recibe una clave Bearer de alcance `merchant_store_admin` y solo ve productos y pedidos de sus comercios, sin datos del cliente. Esa cuenta no entra a `/web`, `/json/2` ni XML-RPC. Este punto cierra la historia con pruebas globales de aislamiento.

## Alcance

- Tests nuevos `TestMerchantStoreApiIsolation` en `own_modules/merchant_store/tests/test_merchant_store_api_isolation.py`, registrados en `tests/__init__.py`.
- Compañía: cuenta de la compañía A con Bearer admin no lista ni abre producto, variante o pedido de un comercio de la compañía B (`merchant_id` de B → 404). El slug `X-Company-Slug` no autentica ni cambia la compañía de la cuenta.
- ORM con el `env` de la cuenta API: no lee `res.partner` ni la instantánea de dirección del pedido visible; no lee otros `res.users`; no escribe `sale.order`, `merchant_store.merchant` ni tarifas de mensajería; no lee comercios no asignados.
- Cierre de brechas: `/jsonrpc` con la contraseña o la clave de alcance de la cuenta API falla. Una clave `rpc` o global de personal interno no autentica las rutas admin. El Bearer admin no autentica checkout ni pedidos de cliente.
- Cuenta inactiva: login 401; una clave ya emitida deja de autenticar.
- Personal y cliente intactos: el personal de Comercios sigue viendo productos y pedidos de su compañía en el backend. El catálogo de cliente de un comercio sigue respondiendo. Un producto creado por la API de administración sigue fuera de Tienda Apk (`order_bridge_visible=False`).
- Si un test revela una fuga de aislamiento o de acceso, corregir solo esa fuga en `merchant_store` (ACL, `ir.rule`, auth o serialización).
- Versión de `merchant_store`.

## Fuera de este punto

Nuevas rutas, OpenAPI, prompt, logout, alta de responsables por API, cambio de estado de pedido, stock, CRUD de comercios, y cualquier cambio a las APIs de cliente o a Tienda Apk salvo que un test demuestre una regresión causada por esta API.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; prefijo, auth, grupo y OpenAPI distintos de la API de cliente.
- Cuentas solo API; sin `base.group_user` ni `base.group_portal`. REST propio, no JSON-2.
- Varios comercios por cuenta; comercio no asignado o de otra compañía → 404.
- Solo productos y pedidos de comercios asignados y de la misma `company_id`.
- Pedidos sin PII. Operaciones de negocio con el `env` del usuario autenticado.
- Productos de comercio fuera de Tienda Apk. Personal interno intacto.
- Tenancy: la compañía sale del usuario. Si Comercios está apagado, 404.

## Comprobación

- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiIsolation'`
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiLogin,/merchant_store:TestMerchantStoreApiAssignment,/merchant_store:TestMerchantStoreApiProducts,/merchant_store:TestMerchantStoreApiOrders'`
- `./own_modules/scripts/run_tests.sh merchant_store`
