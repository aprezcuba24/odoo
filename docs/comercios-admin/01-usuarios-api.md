# Punto 1: grupo y usuarios API

Plan corto del ítem 1 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El personal de la tienda crea en el backend las cuentas de responsables de comercio. Esas cuentas usan un grupo nuevo, distinto de `group_merchant_store_user` y `group_merchant_store_manager`.

## Alcance

- Grupo `merchant_store.group_merchant_store_api` sin `privilege_id` y sin implicar grupos internos, de portal, de ventas ni de personal de Comercios.
- Extensión de `res.users`: alta con nombre, login, contraseña, compañía y `active`; `group_ids` forzados al grupo API; restricción de que ese grupo no conviva con `base.group_user`, `base.group_portal`, `base.group_public`, `group_merchant_store_user` ni `group_merchant_store_manager`.
- Listado y formulario bajo el menú Comercios, para `group_merchant_store_user` y `base.group_system`.
- Alta y edición por un camino acotado con `sudo()`: solo usuarios del grupo API de la compañía del operador; el grupo API se fija siempre.
- Tests de grupo, alta, aislamiento por compañía y de que un usuario interno de Comercios no se convierte en cuenta API.
- Versión de `merchant_store` y registro de vistas, modelo y tests.

## Fuera de este punto

Asignación usuario↔comercios y `ir.rule` por comercio (punto 2). Login, clave `merchant_store_admin` y bloqueo de `/web`, JSON-2 y RPC (punto 3). ACL de productos, variantes, precios y pedidos (puntos 4–7). OpenAPI y prompt (punto 8). Rutas de cliente y grupos de personal interno.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`: no se crea módulo nuevo.
- Cuentas solo API: creadas en backend; sin backend Odoo.
- El usuario de API no tiene `base.group_user` ni `base.group_portal`.
- Personal interno intacto: los grupos `group_merchant_store_user` y `group_merchant_store_manager` siguen editando en el backend.
- Tenancy: la compañía sale del usuario y de sus comercios.

## Comprobación

- Tras actualizar `merchant_store`, el grupo existe por xmlid y el menú de responsables aparece en Comercios.
- Crear una cuenta desde esa pantalla: tiene el grupo API, `share` verdadero, y no entra en los grupos de personal.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiUser'`
- `./own_modules/scripts/run_tests.sh merchant_store`
