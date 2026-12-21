# Plan general del publicador WhatsApp en single y multi-tenant

Una sola extensión Chrome debe funcionar en la instancia single-tenant y en `https://odoo.vendelo360.app`. La autenticación sigue siendo el login de Odoo. Cada usuario solo publica datos de su compañía.

## Historia de usuario

- **Quién**: operador de una tienda, ya logueado en Odoo, con acceso a Tienda Apk.
- **Necesidad**: pulsar **Mandar a WhatsApp** en single-tenant y en multi-tenant con la misma extensión, viendo solo el catálogo y los mensajes de su compañía.
- **Por qué**: el manifiesto actual solo inyecta el puente en el origen Railway de single-tenant. En multi-tenant Odoo avisa que la extensión no respondió.
- **Resultado observable**: en ambos orígenes la cola llega a WhatsApp; el usuario A no obtiene productos ni mensajes de la compañía B.
- **Fuera de esta historia**: Facebook, Chrome Web Store, login propio de la extensión, API keys, `company_slug` en el publicador, cuentas WhatsApp por compañía.

## Cómo se trabaja

1. Al empezar un punto, escribir un plan corto en esta carpeta.
2. Implementar solo ese punto.
3. Revisar el código.
4. Marcar el ítem de la checklist.
5. Abrir el siguiente punto solo entonces.

No se implementa todo junto. Los planes individuales se crean al abrir cada punto; no anticiparlos.

## Lo que ya existe

### Autenticación hoy (single-tenant)

La extensión **no inicia sesión** y **no llama a Odoo**. No hay token, API key ni `company_slug`. Quien autentica es Odoo, con la cookie de sesión del navegador.

1. El usuario abre `https://odoo-production-d509.up.railway.app` e inicia sesión. Odoo deja la cookie.
2. Entra a **Tienda Apk → Operaciones → Whatsapp**. El menú exige `sales_team.group_sale_salesman` ([`own_modules/order_bridge/views/order_bridge_menu.xml`](../../own_modules/order_bridge/views/order_bridge_menu.xml)). Sin sesión, Odoo redirige al login.
3. La pantalla OWL llama por ORM con esa cookie:
   - `product.product.get_whatsapp_publisher_products`
   - `order_bridge.whatsapp.message.get_whatsapp_publisher_messages`
   El servidor usa `env.company` y las `ir.rule` del usuario.
4. Las fotos se bajan con `fetch(..., { credentials: "same-origin" })` en [`whatsapp_publisher.js`](../../own_modules/order_bridge/static/src/whatsapp_publisher/whatsapp_publisher.js).
5. **Mandar a WhatsApp** hace `window.postMessage` con la lista ya armada. [`odoo-bridge.js`](../../extensions/product-publisher/src/odoo-bridge.ts) solo se inyecta si el origen está en el manifiesto, comprueba `event.origin` y reenvía los ítems. No reenvía cookies.
6. WhatsApp Web usa la sesión de WhatsApp del usuario, independiente de Odoo.

En single-tenant hay una compañía principal. El aislamiento fuerte entre negocios no hace falta porque hay un solo negocio en esa BD.

### Autenticación en multi-tenant (se mantiene)

Mismo flujo en `https://odoo.vendelo360.app`. La cookie es de ese origen. Tras el onboarding el usuario queda con **solo su compañía** ([`docs/RAILWAY_MULTI_COMPANY_CHECKLIST.md`](../RAILWAY_MULTI_COMPANY_CHECKLIST.md)). El publicador no usa `X-Company-Slug`: eso es de la API de la APK, donde no hay usuario Odoo.

Lo que hoy impide usarlo en multi-tenant es el manifiesto: `odoo-bridge.js` no se inyecta en `odoo.vendelo360.app`. No es un fallo de login.

La extensión no debe aceptar un `company_id` de la página como prueba de identidad. El servidor ya resolvió productos y mensajes con la sesión. Si más adelante se envía `company`, es solo etiqueta visual en WhatsApp.

### Piezas

- [`extensions/product-publisher/manifest.shared.ts`](../../extensions/product-publisher/manifest.shared.ts): un origen → `host_permissions` y `content_scripts` de `odoo-bridge.js`. Se extiende a varios orígenes.
- [`extensions/product-publisher/.env`](../../extensions/product-publisher/.env): origen single-tenant Railway. No se commitea el valor de producción como único origen.
- [`extensions/product-publisher/src/odoo-bridge.ts`](../../extensions/product-publisher/src/odoo-bridge.ts): reenvía `START_PUBLISH`; no autentica. Se reutiliza.
- [`own_modules/order_bridge/static/src/whatsapp_publisher/whatsapp_publisher.js`](../../own_modules/order_bridge/static/src/whatsapp_publisher/whatsapp_publisher.js): ORM con sesión + `postMessage`. Se reutiliza; un punto posterior puede añadir la etiqueta de compañía.
- [`own_modules/order_bridge/models/product_product.py`](../../own_modules/order_bridge/models/product_product.py): catálogo de `env.company`. No se reescribe el RPC; el punto de aislamiento añade tests.
- [`own_modules/order_bridge/models/whatsapp_message.py`](../../own_modules/order_bridge/models/whatsapp_message.py): mensajes de `env.company`. Ya hay test de otra compañía en [`test_whatsapp_messages.py`](../../own_modules/order_bridge/tests/test_whatsapp_messages.py).
- [`own_modules/company_onboarding/security/company_onboarding_security.xml`](../../own_modules/company_onboarding/security/company_onboarding_security.xml): productos solo de las compañías del usuario. No se toca.
- Cola en `chrome.storage.local` clave `odoo-pp:publish-queue:v1`: un solo hueco, sin origen ni compañía.
- `extensions/**/dist/` está en `.gitignore`. Hay que recompilar e instalar unpacked de nuevo.

El dominio de productos del publicador admite `company_id=False`. En multi-tenant las `ir.rule` de onboarding recortan. En single-tenant los productos compartidos siguen siendo válidos. Ese dominio no se cambia en estas fases.

## Dónde vive

`extensions/product-publisher` (orígenes del manifiesto y, más adelante, etiqueta de cola) y el cliente OWL de `order_bridge` si hace falta enviar el nombre de compañía. El aislamiento de datos sigue en Odoo (sesión + `ir.rule`). Sin la extensión, Odoo sigue igual. Sin ampliar los orígenes, multi-tenant no puede iniciar la cola.

## Arquitectura

- **Límites y dueño de datos**: Odoo posee catálogo, stock, mensajes y slug. La extensión guarda en el navegador la cola que la página ya armó. WhatsApp Web es la sesión del usuario.
- **Extensión vs creación**: se extiende la lista de orígenes del manifiesto. El login de Odoo y los RPC del publicador se reutilizan. No hay API nueva ni login de extensión.
- **Invariantes**:
  - Sin sesión Odoo no hay catálogo ni mensajes.
  - Un usuario tenant solo lee su compañía.
  - La extensión no recibe cookies ni llama a `/web` o `/json`.
  - El puente solo corre en orígenes listados; `event.origin` es el de la página.
  - La cola nueva sustituye a la anterior.
- **Integraciones y contratos**: `START_PUBLISH` lleva `items` ya filtrados por el servidor. El puente no añade credenciales. Un `company` en el payload, si se añade, es etiqueta, no identidad.
- **Restricciones**: MV3 exige declarar cada origen; un origen nuevo implica recompilar y recargar unpacked. `dist/` no se commitea. Tenancy: sesión + `company_ids`, no slug.
- **Para después**: orígenes configurables en runtime, Facebook, varias colas a la vez.

```mermaid
sequenceDiagram
  participant User as Usuario
  participant Odoo as OdooSesion
  participant Bridge as odooBridge
  participant Ext as Extension
  participant WA as WhatsAppWeb

  User->>Odoo: login cookie
  Odoo->>Odoo: ORM catalogo de env.company
  Odoo->>Bridge: postMessage items ya filtrados
  Bridge->>Ext: cola local sin cookies
  User->>WA: publica con sesion WhatsApp
```

## Decisiones cerradas

- **Misma autenticación que single-tenant**: sesión Odoo. No se añade login ni slug al publicador.
- **Cada usuario, su compañía**: se apoya en `company_ids` + `env.company` + reglas existentes. Un punto de tests comprobará que el publicador de A no devuelve productos de B.
- **Una extensión para ambos orígenes**: single-tenant Railway, `https://odoo.vendelo360.app` y `http://localhost:8069`.
- **Variable de build**: `VITE_ODOO_ORIGINS` (comas). Si falta, se acepta `VITE_ODOO_ORIGIN`.
- **Una cola**: **Mandar a WhatsApp** sustituye la cola anterior.
- **Paso a paso**: cada punto se abre solo cuando el anterior está cerrado.

## Glosario

- **Origen Odoo**: esquema + host + puerto de la pestaña (`https://odoo.vendelo360.app`). El manifiesto lista orígenes; no lista compañías.
- **Puente**: `odoo-bridge.js`, content script en la pestaña de Odoo que reenvía `postMessage` a la extensión.
- **Cola**: lista de productos y bloques de texto guardada en el navegador para publicar en WhatsApp Web.
- **Usuario tenant**: usuario de multi-tenant con una sola compañía en `company_ids`.

## Fuera de estas fases

- Facebook y el compositor no cableado.
- Publicar en Chrome Web Store.
- Login, API key o `company_slug` dentro de la extensión.
- Varias colas simultáneas por compañía.
- Orígenes editables en runtime sin recompilar.
- Cambiar el proyecto Railway single-tenant o su dominio.

## Checklist

- [x] **0. Este documento.** `docs/product-publisher-multitenant/PRODUCT_PUBLISHER_MULTITENANT.md`.
- [x] **1. Varios orígenes.** El puente se inyecta en single-tenant, multi-tenant y local. Plan: [`01-varios-origenes.md`](01-varios-origenes.md).
- [ ] **2. Aislamiento por compañía.** El publicador de un usuario tenant solo entrega su catálogo y sus mensajes.
- [ ] **3. Cola etiquetada.** WhatsApp muestra de qué origen y compañía vino la cola (etiqueta, no credencial).
- [ ] **4. Docs de uso.** README de la extensión y guía Tienda Apk.

## Siguiente paso

Abrir el **punto 2** con un plan corto en `docs/product-publisher-multitenant/02-aislamiento-compania.md`.
