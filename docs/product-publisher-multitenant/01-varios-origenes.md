# Punto 1: varios orígenes

Plan corto del ítem 1 de [`PRODUCT_PUBLISHER_MULTITENANT.md`](PRODUCT_PUBLISHER_MULTITENANT.md).

## Parte de la historia que cubre

El operador pulsa **Mandar a WhatsApp** en single-tenant, en `https://odoo.vendelo360.app` y en local con la misma extensión. Hoy el manifiesto solo lista el origen Railway de single-tenant, así que en multi-tenant Odoo avisa que la extensión no respondió.

## Alcance

- `resolveOdooOrigins()` en [`extensions/product-publisher/manifest.shared.ts`](../../extensions/product-publisher/manifest.shared.ts): lee `VITE_ODOO_ORIGINS` separado por comas; si falta, acepta `VITE_ODOO_ORIGIN`; si tampoco hay, usa `http://localhost:8069`.
- Cada token se normaliza con `new URL(raw).origin`. Se descartan vacíos e inválidos. Se deduplica. Si la lista queda vacía, se vuelve a `http://localhost:8069`.
- El manifiesto emite un match `${origin}/*` por origen en `host_permissions` y en el content script de `odoo-bridge.js`. WhatsApp Web no cambia.
- [`vite.config.ts`](../../extensions/product-publisher/vite.config.ts) copia `VITE_ODOO_ORIGINS` desde `.env` a `process.env` al escribir el manifiesto.
- [`.env.example`](../../extensions/product-publisher/.env.example) documenta `VITE_ODOO_ORIGINS` con los tres orígenes. El `.env` local se alinea; no se commitea.

## Fuera de este punto

- Tests de aislamiento por compañía (punto 2).
- Etiqueta de origen y compañía en la cola (punto 3).
- README de la extensión y guía Tienda Apk (punto 4).
- Login, API key, `company_slug`, Facebook, Chrome Web Store, orígenes editables en runtime.
- Cambios en `odoo-bridge.ts`, `whatsapp_publisher.js`, RPC y cola.

## Decisiones e invariantes que aplica

- **Una extensión para ambos orígenes**: single-tenant Railway, `https://odoo.vendelo360.app` y `http://localhost:8069`.
- **Variable de build**: `VITE_ODOO_ORIGINS` (comas). Si falta, se acepta `VITE_ODOO_ORIGIN`.
- **Misma autenticación que single-tenant**: sesión Odoo. El puente no recibe cookies ni llama a `/web` o `/json`.
- El puente solo corre en orígenes listados; `event.origin` es el de la página.
- MV3 exige declarar cada origen; un origen nuevo implica recompilar y recargar unpacked. `dist/` no se commitea.

## Comprobación

- `cd extensions/product-publisher && npm run build`
- `dist/manifest.json` lista los tres orígenes en `host_permissions` y en `matches` de `odoo-bridge.js`.
- Sin `VITE_ODOO_ORIGINS`, un `.env` con solo `VITE_ODOO_ORIGIN` sigue generando un único origen.
- Manual tras Load unpacked: **Mandar a WhatsApp** deja de mostrar «La extensión no respondió» en cada origen disponible. Si multi-tenant o Railway no están a mano, verificar al menos local y el contenido del manifiesto.
