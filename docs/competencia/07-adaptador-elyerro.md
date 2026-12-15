# Punto 7: Adaptador El Yerro

Plan corto del ítem 7 de [`COMPETENCIA.md`](COMPETENCIA.md).

## Parte de la historia que cubre

El personal registra un negocio de El Yerro como sitio, lanza una corrida a mano y obtiene ofertas normalizadas de ese catálogo público. El mismo adaptador sirve para otros bodegones del marketplace: solo cambia el slug en los metadatos.

## Alcance

- Adaptador `elyerro` en `own_modules/competitor_watch/adapters/elyerro.py`. Código `elyerro`. Declara `required_metadata_keys = ('business_slug',)`.
- Método: una sola `GET` pública `https://elyerromenu.com/b/api/{business_slug}/home?view=full` (la misma que hace el frontend Nuxt). Sin login. Base de API fija en el adaptador; la URL del sitio es la ficha pública y no se usa para armar la petición.
- Mapeo: `external_id` = `_id`, nombre, moneda de `catalogue.currency`, precio de venta (`offerPrice` si `inOffer` y `offerPrice` > 0; si no, `price`), URL `https://elyerromenu.com/b/{business_slug}/product/{slug}`. Sin código de barras en esta fase.
- Se omiten agotados (`soldOut`) y filas sin nombre, sin `_id` o con precio inválido. Slug inválido (`[^a-z0-9-]`), red, HTTP no 200 o JSON inesperado: `AdapterError` y la corrida queda `failed`.
- Alta del sitio manual (no hay XML de datos). Ejemplo L&G: código `elyerro`, URL `https://elyerromenu.com/b/l-and-g-bodegon`, metadatos `{"business_slug": "l-and-g-bodegon"}`.
- Tests con `requests` mockeado, sin red. Versión del módulo a `19.0.1.6.0`. Sigue dependiendo solo de `product`.

## Fuera de este punto

Detalle por producto (N llamadas para `sku`), query `seller`, otros marketplaces, cron, login, Playwright y sembrar el sitio L&G en XML.

## Decisiones e invariantes que aplica

- Un código de adaptador, un adaptador. Dos sitios pueden compartir `elyerro` y diferir en `business_slug`.
- El núcleo no interpreta las claves; solo valida las exigidas y pasa los metadatos.
- Sin credenciales en los metadatos. Solo el catálogo público.
- Railway sigue con el mismo contenedor; no se añade Playwright.
- El módulo no escribe `list_price` ni `standard_price`.

## Comprobación

- Registro: `get_adapter('elyerro')` y clave `business_slug` exigida.
- Mock: la URL incluye el slug; precio de oferta; moneda del catálogo; se omiten agotados; slug inválido y HTTP de error fallan.
- Corrida con mock: reporte `done` con las ofertas mapeadas.
- `./own_modules/scripts/run_tests.sh competitor_watch`
