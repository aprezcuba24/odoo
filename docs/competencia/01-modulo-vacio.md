# Punto 1: módulo vacío `competitor_watch`

Plan corto del ítem 1 de [`COMPETENCIA.md`](COMPETENCIA.md). Solo el esqueleto: sin sitios, corridas ni comparación.

## Parte de la historia que cubre

El personal puede instalar Competencia en el backend. El menú existe y, con `company_onboarding`, permanece apagado hasta que la compañía lo encienda. Todavía no hay sitios, corridas ni comparación.

## Alcance

- Módulo instalable `own_modules/competitor_watch` con `depends: ['product']`, `application: True`, versión `19.0.1.0.0`, nombre visible **Competencia**.
- Categoría, privilegio y grupos Usuario / Responsable Competencia (mismo patrón Odoo 19 que Comercios). El usuario implica `base.group_user`; el responsable implica al usuario. Sin grupos de ventas.
- `ir.model.access.csv` solo con cabecera (sin modelos). Sin `ir.rule`.
- Menú raíz «Competencia» (`menu_competitor_watch_root`), sin hijos ni acciones.
- App opcional por compañía en `company_onboarding` (`code`: `competitor_watch`), apagada por defecto; el menú se oculta hasta marcar la casilla en Aplicaciones.
- El alta de compañías no recibe el grupo nuevo. No se tocan `order_bridge`, `merchant_store`, `bi_analytics` ni `sale_margin`.

## Fuera de este punto

Sitio, corrida, ofertas, equivalencias, comparación, pantalla de análisis y cualquier adaptador (puntos 2–6).

## Decisiones e invariantes que aplica

- Módulo aparte en `own_modules/competitor_watch`, depende solo de `product`. El resto arranca sin él.
- App opcional, mismo mecanismo que Comercios, apagada por defecto. La lógica de onboarding no cambia.
- Sin modelos de negocio en este punto. Sin cron, sin red, sin Playwright.

## Comprobación

- Instalar el módulo; menú y grupos existen por xmlid.
- Con `company_onboarding`, el menú raíz está en la lista de menús ocultos de apps opcionales hasta activar la casilla (un root vacío sin acción no entra en `_visible_menu_ids` de Odoo hasta que el punto 2 añada pantallas).
- `./own_modules/scripts/run_tests.sh competitor_watch`
- `./own_modules/scripts/run_tests.sh company_onboarding`
