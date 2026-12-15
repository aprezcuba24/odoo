# Punto 4: Equivalencias

Plan corto del ítem 4 de [`COMPETENCIA.md`](COMPETENCIA.md).

## Parte de la historia que cubre

El personal, en un reporte ya lanzado, ve qué producto propio corresponde a cada oferta, confirma o rechaza, y la confirmación (identificador externo → `product.product`) vuelve a aplicarse en la corrida siguiente. Sin confirmación no hay comparación. Los márgenes siguen siendo el punto 5.

## Alcance

- Modelo `competitor_watch.equivalence`: oferta única, compañía, producto (`product.product`), estado (`suggested` / `confirmed` / `rejected`) y motivo (`barcode`, `default_code`, `name`, `reused`, `manual`). `company_id` obligatorio con `ir.rule`. Accesos como la oferta. Sin menú propio; se ve en la corrida.
- Al terminar una corrida `done` con ofertas, se asignan equivalencias. Una corrida `failed` no crea ofertas ni equivalencias. El reporte anterior no se reescribe.
- Orden por oferta: reutilizar la última confirmación del mismo sitio e `external_id` (producto aún elegible → `confirmed` / `reused`); si no, código de barras único → `suggested` / `barcode`; si el barcode no coincidió con ningún producto, comparar `offer.barcode` con `default_code` único → `suggested` / `default_code`; si los códigos no encontraron candidatos, nombre normalizado único → `suggested` / `name`. Varios candidatos en un paso de código no eligen y no siguen con nombre. Cero o varios en nombre: sin fila. No se compara `external_id` con `default_code`.
- Producto elegible: `sale_ok`, activo, compañía vacía o la de la oferta; sin `merchant_id` cuando el campo existe. Dominio del many2one en vista; `_get_view` añade `merchant_id` solo si existe. Sin dependencia de `merchant_store`.
- En la lista de ofertas del reporte: producto, estado y motivo editables para emparejar; Confirmar y Rechazar. Confirmar exige producto elegible; si el producto no es el de la sugerencia, `reason='manual'`. Cambiar el producto de una confirmada la deja en `suggested`. Rechazar deja `rejected`. Confirmar sin producto: `UserError`.
- Versión del módulo a `19.0.1.3.0`. Sigue dependiendo solo de `product`.

## Fuera de este punto

Precio propio, costo, margen actual y margen al precio del competidor (punto 5). Listado de análisis filtrable (punto 6). Confirmar sola, cron, escribir `list_price` o `standard_price`, red, Playwright y adaptadores de sitios reales.

## Decisiones e invariantes que aplica

- Emparejar es sugerir y confirmar. Código de barras o referencia interna iguales proponen; el nombre parecido solo sugiere. Sin confirmación no hay comparación.
- La equivalencia (identificador externo → producto) se reutiliza en la corrida siguiente; los números, no. Este punto no congela cifras.
- `company_id` obligatorio en la equivalencia, con `ir.rule` por compañía.
- Solo variantes vendibles de la compañía, sin `merchant_id` cuando el campo existe. Se lee `product.product`; no se hereda el producto.
- El módulo no escribe precio ni costo.

## Comprobación

- Código de barras único del fixture (`8500000000017` / `fix-arroz`): `suggested`, no `confirmed`.
- Un `default_code` igual al barcode de la oferta, sin coincidencia de barcode: `suggested` / `default_code`. Dos productos con el mismo `default_code`: sin fila.
- Nombre único parecido: `suggested` / `name`. Dos parecidos: sin fila. El nombre no confirma.
- Confirmar y rechazar. Confirmar un producto no vendible, de otra compañía, o con `merchant_id` si el campo existe: error.
- Segunda corrida reutiliza la confirmación como `confirmed` / `reused` y no altera la equivalencia del primer reporte.
- Un producto de prueba conserva `list_price` y `standard_price`. Aislamiento por compañía.
- `./own_modules/scripts/run_tests.sh competitor_watch`
- `./own_modules/scripts/run_tests.sh company_onboarding`
