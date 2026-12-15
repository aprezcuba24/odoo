# Punto 5: Comparación

Plan corto del ítem 5 de [`COMPETENCIA.md`](COMPETENCIA.md).

## Parte de la historia que cubre

El personal confirma la equivalencia y, en ese reporte, ve su precio, el del competidor, su costo y el margen si igualara ese precio. Reabrir el reporte muestra esas cifras, no las de hoy. Una corrida nueva no reescribe la anterior.

## Alcance

- Cifras congeladas en `competitor_watch.equivalence` (no hay modelo nuevo; la equivalencia ya es de una oferta de un reporte). Campos almacenados, solo lectura en vista:
  - `own_price`, `own_cost`, `own_currency` (código de la moneda de la compañía en ese momento)
  - `margin_percent` y `margin_percent_defined`
  - `competitor_margin_percent` y `competitor_margin_defined`
- Se leen en la compañía de la equivalencia, sin contexto de UdM: `product.with_company(company).lst_price` y `.standard_price`. No se asignan `list_price` ni `standard_price`. Sin dependencia de `sale_margin` y sin conversor.
- Fórmula, ratio como en el margen de venta (0.25 se muestra 25 %):
  - Margen actual = `(lst_price - standard_price) / lst_price` solo si costo > 0 y precio propio > 0.
  - Margen al precio del competidor = `(offer.price - standard_price) / offer.price` solo si el código ISO de `offer.currency` coincide con la moneda de la compañía, costo > 0 y precio de la oferta > 0.
  - Costo vacío o cero: se guardan precio propio y costo 0; los dos flags quedan en falso y ningún ratio se guarda como 1.
  - Moneda distinta: se guardan los dos precios y, si el costo sirve, el margen actual. El margen al precio ajeno no se calcula.
- Cuándo se congela:
  - Al pasar a `confirmed` (`action_confirm`) y al crear ya confirmada (`reused` en `assign_for_report`).
  - Volver a pulsar Confirmar, ya confirmada, no refresca las cifras.
  - Pasar a `suggested` (cambiar el producto) o a `rejected` borra las cifras. Sin confirmación no hay comparación.
  - La corrida siguiente reutiliza el producto, no los números: su equivalencia nueva congela el `lst_price` y el `standard_price` de ese momento. El reporte anterior no cambia.
- En las listas y el formulario de oferta: columnas de solo lectura vía related en la oferta (precio propio, precio competidor, costo, margen actual y margen al precio competidor). Visibles solo con equivalencia confirmada; el margen se oculta si su flag es falso. Sin menú ni filtro nuevo.
- Versión `19.0.1.4.0`. Sigue dependiendo solo de `product`.

## Fuera de este punto

Listado de reportes filtrable por sitio para decidir el precio (punto 6). Escribir `list_price` o `standard_price`, cron, confirmar sola, red, Playwright, adaptadores reales, alertas, gráficos y conversión de moneda.

## Decisiones e invariantes que aplica

- Al confirmar se congelan precio propio, costo y márgenes. Reabrir el reporte muestra esas cifras, no las de hoy.
- La comparación lee `lst_price` y `standard_price` de la variante en la compañía, y no escribe esos campos.
- Costo vacío o cero no se guarda como margen del 100 %. Moneda distinta: se muestran los dos precios y no se calcula el margen al precio ajeno.
- La equivalencia se reutiliza; los números, no. Sin confirmación no hay comparación.
- `product.product` sigue siendo dueño del precio y del costo vivos.

## Comprobación

- Confirmar con moneda de la compañía = CUP (la del fixture): congela `lst_price`, `standard_price` y los dos ratios. Cambiar después el precio y el costo del producto no cambia el reporte.
- Segunda corrida, con precios ya cambiados, congela los números nuevos y deja intacta la primera.
- Costo 0: flags en falso y ratios distintos de 1.
- Moneda de la compañía distinta de CUP: hay precio propio, costo y margen actual; no hay margen al precio ajeno.
- Sugerida no congela. Rechazar o cambiar el producto borra las cifras. Confirmar de nuevo congela el producto nuevo.
- `list_price` y `standard_price` del producto no los escribe el módulo. Aislamiento por compañía.
- `./own_modules/scripts/run_tests.sh competitor_watch`
- `./own_modules/scripts/run_tests.sh company_onboarding`
