# Punto 11: comercios inactivos

Plan corto del ítem 11 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El personal asigna comercios deshabilitados a un responsable. Esa cuenta gestiona el catálogo, consulta pedidos y ve el dashboard de esos comercios. El catálogo de cliente sigue ocultando el comercio deshabilitado.

## Alcance

- `merchant_store_merchant_ids` usa `active_test=False` y muestra `Nombre (deshabilitado)` en el selector de Responsables.
- La API de administración resuelve y opera comercios asignados aunque estén inactivos.
- Las imágenes no públicas de la API de administración llevan `access_token`.
- `GET /api/merchant_store/admin/merchants` lista los comercios asignados, activos o deshabilitados.
- Tests de asignación, gestión, imágenes firmadas y aislamiento del listado.
- OpenAPI de administración, `prompt-app.md` y versión de `merchant_store`.

## Fuera de este punto

CRUD de comercios por API, reactivar o deshabilitar un comercio desde la app externa, y cambios al catálogo o al checkout de cliente.

## Comprobación

- Tras actualizar `merchant_store`, el formulario de Responsables permite asignar un comercio deshabilitado.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiAssignment,/merchant_store:TestMerchantStoreApiInactiveMerchant'`
- `./own_modules/scripts/run_tests.sh merchant_store`
