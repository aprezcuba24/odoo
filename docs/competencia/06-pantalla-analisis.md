# Punto 6: Pantalla de análisis

Plan corto del ítem 6 de [`COMPETENCIA.md`](COMPETENCIA.md).

## Parte de la historia que cubre

El personal abre los reportes de su compañía, filtra por sitio y abre uno pasado o el último. En ese reporte ve, por producto confirmado, el precio propio, el del competidor, el costo y el margen si igualara ese precio, para decidir si bajarlo. No se escribe `list_price` ni `standard_price`.

## Alcance

- Menú **Análisis** bajo Competencia (`sequence` 20, después de Sitios), mismos grupos que el menú raíz, acción la de reportes ya existente (`create` en falso). Sin dominio de sitio: la compañía la pone la regla.
- En la búsqueda de reportes, agrupar por sitio. Se mantienen el campo Sitio y los filtros Hechas / Fallidas. Sin filtro por defecto, para que «el último» sea la última corrida, también si falló.
- El formulario que se abre no cambia: la comparación ya está en las ofertas confirmadas. El stat button **Corridas** del sitio sigue igual.
- Versión `19.0.1.5.0`. Sigue dependiendo solo de `product`. Sin modelo nuevo.
- El menú nuevo es hijo de `menu_competitor_watch_root`. `company_onboarding` ya oculta los descendientes de ese raíz; no se toca `optional_app_data.xml` ni la lógica de onboarding.

## Fuera de este punto

Escribir precios, cron, confirmar sola, red, Playwright, adaptadores reales, alertas, gráficos y conversión de moneda. No se recalculan márgenes al abrir el reporte. Los adaptadores de sitios reales se agregan cuando se nombre el sitio.

## Decisiones e invariantes que aplica

- El reporte se conserva: sirve para analizar después. Las cifras de precio propio, costo y margen quedan en ese reporte.
- El módulo no escribe `list_price` ni `standard_price`.
- `company_id` obligatorio en el reporte, con `ir.rule` por compañía (ya existente).
- App opcional: el menú Análisis se oculta con el raíz hasta que la compañía encienda Competencia.

## Comprobación

- El menú Análisis existe, cuelga de Competencia y abre `competitor_watch.report` sin dominio de sitio.
- La vista de búsqueda agrupa por `site_id`.
- Un usuario de otra compañía no ve esos reportes (la regla actual).
- `./own_modules/scripts/run_tests.sh competitor_watch`
- `./own_modules/scripts/run_tests.sh company_onboarding`
