# Plan general de la API de administración de comercios

Contexto para que responsables de un comercio gestionen productos, variantes, precios y consulten pedidos desde una aplicación externa, sin entrar al backend de Odoo.

## Historia de usuario

- **Quién**: responsables de un comercio, creados por el personal de la tienda en el backend.
- **Necesidad**: una aplicación externa gestiona el catálogo de los comercios asignados y consulta sus pedidos.
- **Por qué**: hoy el catálogo de comercios solo se edita en Odoo. [`docs/comercios/COMERCIOS.md`](../comercios/COMERCIOS.md) dejó el portal del comerciante fuera.
- **Resultado observable**: el responsable entra con usuario y contraseña, recibe una clave Bearer de alcance limitado, y puede crear, editar, listar, desactivar y eliminar productos; gestionar variantes y precios; ver pedidos de su comercio sin datos del cliente. Esa cuenta no entra a `/web`, `/json/2` ni XML-RPC.
- **Fuera de esta historia**: la app en sí (solo el contrato y un prompt), cambiar el estado del pedido, confirmar, stock, facturas, CRUD de comercios, tarifas de mensajería, y las APIs actuales de cliente.

## Cómo se trabaja

1. Al empezar un punto, escribir un plan corto en esta carpeta.
2. Implementar solo ese punto.
3. Revisar el código.
4. Marcar el ítem de la checklist.
5. Abrir el siguiente punto solo entonces.

No se implementa todo junto. Los planes individuales se crean al abrir cada punto; no anticiparlos.

## Lo que ya existe

- [`own_modules/merchant_store/models/merchant.py`](../../own_modules/merchant_store/models/merchant.py): comercio (`merchant_store.merchant`) con `company_id`. Se reutiliza.
- [`own_modules/merchant_store/models/product_template.py`](../../own_modules/merchant_store/models/product_template.py): `merchant_id` y aislamiento (`order_bridge_visible=False`, compañía del comercio). Se reutiliza. No se reimplementa el producto.
- [`own_modules/merchant_store/views/product_template_views.xml`](../../own_modules/merchant_store/views/product_template_views.xml): campos de alta y edición (nombre, precio, moneda, impuestos, UdM, descripción, imagen, atributos). Contrato de datos de la API de escritura.
- [`own_modules/merchant_store/models/product_product.py`](../../own_modules/merchant_store/models/product_product.py): ACL de imagen pública de variantes de comercio. Se reutiliza.
- [`own_modules/merchant_store/models/sale_order.py`](../../own_modules/merchant_store/models/sale_order.py): subórdenes con `merchant_id`. Se reutiliza. La API de administración las lee; no cambia estado.
- [`own_modules/merchant_store/utils/catalog.py`](../../own_modules/merchant_store/utils/catalog.py): dominio del catálogo de cliente (`active`, `sale_ok`, comercio activo). La API de administración no usa ese dominio: el responsable ve también productos desactivados de sus comercios.
- [`own_modules/merchant_store/controllers/`](../../own_modules/merchant_store/controllers/): API de cliente (`/api/merchant_store/`, Bearer de dispositivo). Las rutas de cliente se mantienen. La API de administración se añade en el mismo módulo, con prefijo y auth propios.
- [`own_modules/merchant_store/utils/decorators.py`](../../own_modules/merchant_store/utils/decorators.py): 404 si Comercios está apagado en la compañía. La API de administración reutiliza esa puerta por la compañía del usuario.
- [`own_modules/merchant_store/schemas/`](../../own_modules/merchant_store/schemas/), [`own_modules/merchant_store/scripts/export_openapi.py`](../../own_modules/merchant_store/scripts/export_openapi.py), [`own_modules/merchant_store/docs/openapi.json`](../../own_modules/merchant_store/docs/openapi.json): contrato OpenAPI del cliente. Se añade el contrato de administración sin romper el JSON actual de la app de compra.
- [`own_modules/merchant_store/security/merchant_store_security.xml`](../../own_modules/merchant_store/security/merchant_store_security.xml): grupos de personal interno (`group_merchant_store_user`, `group_merchant_store_manager`). Siguen operando el backend. No se reutilizan para las cuentas API.
- [`own_modules/merchant_store/security/ir.model.access.csv`](../../own_modules/merchant_store/security/ir.model.access.csv): ACL de `merchant_store.merchant` y tarifas. Se amplía con el grupo nuevo y los modelos que la API toca.
- [`own_modules/merchant_store/models/fs_attachment_hook.py`](../../own_modules/merchant_store/models/fs_attachment_hook.py): imágenes de producto a S3 bajo `merchants/{merchant_id}/products/...`. Se reutiliza.
- [`own_modules/order_bridge/models/product_template.py`](../../own_modules/order_bridge/models/product_template.py): `price_currency_id`. Se reutiliza para la moneda del precio.
- [`own_modules/order_bridge/models/sale_order.py`](../../own_modules/order_bridge/models/sale_order.py): `partner_id` e instantánea de dirección (`order_bridge_snapshot_address_id`: calle, teléfono, GPS). El backend de pedidos los muestra al personal. La API de administración no los expone.
- [`own_modules/order_bridge/`](../../own_modules/order_bridge/): dispositivos, slug de compañía, S3, serialización de variantes. No se copia el `device_key`.
- [`addons/rpc/controllers/json2.py`](../../addons/rpc/controllers/json2.py): JSON-2 con `auth='bearer'` y claves de alcance `rpc` o global. Esta API no expone el ORM.
- [`own_modules/company_onboarding/security/company_onboarding_security.xml`](../../own_modules/company_onboarding/security/company_onboarding_security.xml): reglas multi-compañía de productos. Se mantienen. Encima van las reglas por comercio asignado.
- Tests: [`own_modules/merchant_store/tests/`](../../own_modules/merchant_store/tests/) y [`own_modules/scripts/run_tests.sh`](../../own_modules/scripts/run_tests.sh). Se reutiliza el mismo runner.

No se tocan las rutas de cliente, el checkout, el historial de compras ni el catálogo público de Tienda Apk.

## Dónde vive

Todo en [`own_modules/merchant_store`](../../own_modules/merchant_store). No hay módulo nuevo. `order_bridge` sigue sin depender de esta API de administración. Las rutas de cliente (`/api/merchant_store/` con Bearer de dispositivo) siguen igual. La tienda y el catálogo de cliente arrancan sin estas rutas nuevas; al instalar o actualizar `merchant_store` aparecen juntas con el resto del módulo.

## Arquitectura

```mermaid
flowchart LR
    Staff[PersonalTienda] -->|crea usuario y asigna comercios| Backend[OdooBackend]
    App[AppExterna] -->|login usuario y password| Login[POST login]
    Login -->|clave Bearer de alcance merchant_store_admin| App
    App -->|Bearer| AdminAPI[API admin merchant_store]
    AdminAPI --> Products[product.template]
    AdminAPI --> Orders[sale.order]
    Products --> Merchant[merchant_store.merchant]
    Orders --> Merchant
    ClientApp[AppCliente] -->|device Bearer| ClientAPI[API cliente merchant_store]
```

- **Límites y dueño de datos**: productos y pedidos siguen en `product.template` / `product.product` / `sale.order`. `merchant_store` posee también la asignación usuario↔comercio, el login y el contrato HTTP de administración.
- **Extensión vs creación**: se extiende `merchant_store` (modelos, seguridad, controladores, tests, OpenAPI). Se extiende `res.users` con los comercios asignados. Se crean controladores REST de administración con prefijo propio (por ejemplo `/api/merchant_store/admin/`), grupo, reglas y contrato OpenAPI. No se abre JSON-2 a estas cuentas. No se mezclan con las rutas de cliente.
- **Auth**: `POST` de login con usuario y contraseña, usando `res.users.authenticate` / `_check_credentials`. Respuesta: clave `res.users.apikeys` con alcance propio (`merchant_store_admin`), nunca alcance `rpc` ni clave global. Las llamadas siguientes llevan `Authorization: Bearer`. Auth de ruta propia que valida ese alcance. La contraseña no viaja en cada petición. El Bearer de dispositivo de la API de cliente no sirve en estas rutas.
- **Cierre de brechas**: el usuario de API no tiene `base.group_user` ni `base.group_portal`. Se rechaza el login web (`/web/login`, `/web/session/authenticate`). Una clave de este alcance no autentica `/json/2`. XML-RPC/JSON-RPC con esa contraseña también se rechazan. ACL mínimos del grupo nuevo. Operaciones de negocio con el `env` del usuario autenticado (sin `sudo()` de catálogo público), para que las `ir.rule` apliquen.
- **Alcance de comercio**: un usuario puede tener uno o varios comercios. Si tiene uno solo, las peticiones no exigen `merchant_id` y se usa ese. Si tiene varios, `merchant_id` es obligatorio. Un comercio no asignado responde 404.
- **Invariantes**:
  - Solo productos y pedidos de comercios asignados y de la misma `company_id`.
  - Productos de comercio siguen fuera de Tienda Apk, TPV y reportes del negocio (reglas ya en `merchant_store`).
  - Pedidos: sin nombre, teléfono, email, dirección, GPS ni partner del cliente.
  - Imágenes: `fields.Image` o binario con `attachment=True`, descubiertas por el hook S3 existente.
  - Borrar un producto usado en pedidos se rechaza; desactivar (`active=False`) sigue disponible.
- **Integraciones y contratos**: REST JSON, Pydantic, CORS, OpenAPI 3.1. Prefijo distinto al de las rutas de cliente del mismo módulo. El OpenAPI de cliente (`GET /merchant_store/static/openapi.json`) no se rompe; el de administración se publica aparte. Campos de producto: los del formulario actual de Comercios, incluida imagen. Variantes: `product.attribute` y valores ya usados en el menú Comercios. Precios: `list_price` de plantilla, extra de variante y `price_currency_id`.
- **Restricciones**:
  - Seguridad: cuentas solo API, clave de alcance, ACL e `ir.rule` por comercio asignado.
  - Tenancy: la compañía sale del usuario y de sus comercios. El slug de Tienda Apk no autentica a este responsable. Si Comercios está apagado en esa compañía, las rutas de administración responden 404 como las de cliente.
  - Rendimiento: listados paginados, igual que el catálogo de cliente.
  - Despliegue: actualizar `merchant_store`; sin servicio nuevo.
- **Para después**: cambiar estado del pedido, stock, portal web, alta de usuarios por API.

## Decisiones cerradas

- **Todo en `merchant_store`**: no se crea módulo nuevo. El catálogo de cliente y esta API de administración conviven en el mismo módulo, con prefijo, auth, grupo y OpenAPI distintos.
- **Login + clave de alcance**: cumple usuario y contraseña y la práctica de Odoo 19 (Bearer, clave hasheada, caducidad).
- **Cuentas solo API**: creadas en backend; sin backend Odoo.
- **Varios comercios por cuenta**, con comercio implícito si solo hay uno.
- **REST propio, no JSON-2**: JSON-2 expondría métodos públicos del ORM.
- **Pedidos solo lectura y sin PII**.
- **Atributos**: se reutiliza `product.attribute` (hoy compartido en el menú Comercios). La API lista y puede crear atributos y valores porque gestionar variantes lo necesita.
- **Campos de producto**: los del formulario actual de Comercios, incluida imagen.
- **Borrar frente a desactivar**: eliminar es `unlink`; si hay líneas de pedido, se rechaza. Desactivar deja el producto fuera del catálogo de cliente.
- **Personal interno intacto**: los grupos `group_merchant_store_user` y `group_merchant_store_manager` siguen editando en el backend. Las cuentas API usan un grupo nuevo.

## Glosario

- **Responsable de comercio**: usuario API creado en el backend, asignado a uno o varios comercios. Solo llama a esta API.
- **Comercio**: registro `merchant_store.merchant`.
- **Clave de alcance**: API key de `res.users.apikeys` con alcance `merchant_store_admin`.
- **API de cliente**: rutas actuales `/api/merchant_store/` usadas por la app de compra, con Bearer de dispositivo.
- **API de administración**: rutas nuevas de este plan, con login y clave de alcance.

## Fuera de estas fases

Cambiar el estado del pedido, confirmar la suborden, stock, costo, facturas, comisión, liquidación al comerciante, CRUD de comercios, logo del comercio, tarifas de mensajería, alta o baja de responsables por API, portal web, JSON-2 para estas cuentas, y cualquier cambio a las APIs de cliente o a Tienda Apk.

## Checklist

- [x] **0. Este documento.** `docs/comercios-admin/COMERCIOS_ADMIN.md`.
- [x] **1. Grupo y usuarios API.** Grupo y alta de usuarios API en backend, dentro de `merchant_store`. Plan: [`01-usuarios-api.md`](01-usuarios-api.md).
- [x] **2. Asignación y reglas.** Asignación usuario↔comercios y reglas de registro. Plan: [`02-asignacion-reglas.md`](02-asignacion-reglas.md).
- [x] **3. Login y cierre de brechas.** Login, clave de alcance y bloqueo de web, JSON-2 y RPC. Plan: [`03-login-brechas.md`](03-login-brechas.md).
- [x] **4. Productos.** Listar, crear, editar, desactivar y eliminar productos. Plan: [`04-productos.md`](04-productos.md).
- [x] **5. Variantes.** Variantes y atributos. Plan: [`05-variantes.md`](05-variantes.md).
- [x] **6. Precios.** Precios de plantilla, extra de variante y moneda. Plan: [`06-precios.md`](06-precios.md).
- [x] **7. Pedidos.** Pedidos en lectura sin datos del cliente. Plan: [`07-pedidos.md`](07-pedidos.md).
- [x] **8. Contrato.** OpenAPI de administración y prompt para las otras aplicaciones. Plan: [`08-contrato.md`](08-contrato.md).
- [x] **9. Pruebas de aislamiento.** Pruebas de aislamiento y de que la cuenta no entra a otras partes del sistema. Plan: [`09-aislamiento.md`](09-aislamiento.md).
- [x] **10. Dashboard.** Estadísticas del comercio para la app externa. Nota: [`10-dashboard.md`](10-dashboard.md).
- [x] **11. Comercios inactivos.** Asignar comercios deshabilitados y gestionarlos desde la API. Plan: [`11-comercios-inactivos.md`](11-comercios-inactivos.md).

## Siguiente paso

La historia de esta API queda cerrada. No hay otro punto en la checklist.
