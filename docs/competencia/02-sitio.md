# Punto 2: Sitio

Plan corto del ítem 2 de [`COMPETENCIA.md`](COMPETENCIA.md).

## Parte de la historia que cubre

El personal da de alta un sitio competidor (compañía, nombre, URL, código de adaptador, activo y mapa de metadatos) en el backend. Todavía no lanza corridas ni ve ofertas.

## Alcance

- Modelo `competitor_watch.site` con compañía, nombre, URL (`http`/`https`), código de adaptador, activo y mapa de metadatos JSON (objeto o vacío; sin esquema de claves).
- Edición del mapa vía campo de texto en el formulario (`metadata_text` compute/inverse sobre `metadata`).
- `ir.rule` multi-compañía y accesos (Usuario sin unlink; Responsable y system con unlink).
- Listado, formulario, búsqueda y menú hijo **Sitios** bajo Competencia.
- Tests de alta, validaciones, aislamiento y menú.

## Fuera de este punto

Corrida, contrato del adaptador, registro, fixture, ofertas, equivalencias, comparación, pantalla de análisis, cron, red y cualquier sitio real (puntos 3–6).

## Decisiones e invariantes que aplica

- Un código de adaptador y un mapa de metadatos opaco para el núcleo; sin credenciales en el texto de ayuda. Sin validar el código contra un registro (eso es el punto 3).
- `company_id` obligatorio con `ir.rule` por compañía.
- Solo pantallas de este módulo; no se tocan `product`, `order_bridge`, `merchant_store`, `bi_analytics` ni `sale_margin`.
- Sin corrida automática, sin red y sin Playwright.

## Comprobación

- Alta con compañía por defecto; URL inválida y metadatos que no sean objeto rechazados; mapa vacío o con claves arbitrarias aceptados.
- Aislamiento por compañía; usuario sin grupo no lee; menú y acción existen.
- Con `company_onboarding`, el menú Sitios queda oculto mientras la app opcional esté apagada.
- `./own_modules/scripts/run_tests.sh competitor_watch`
- `./own_modules/scripts/run_tests.sh company_onboarding`
