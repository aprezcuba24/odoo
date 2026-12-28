# Dashboard de estadísticas

El responsable consulta KPIs de su comercio desde la app externa. Las rutas usan la misma autenticación, puerta de Comercios y resolución de `merchant_id` que el resto de la API de administración.

## Rutas

- `GET /api/merchant_store/admin/dashboard`: resumen del periodo.
- `GET /api/merchant_store/admin/dashboard/orders-timeseries`: serie diaria para la gráfica.

Query: `merchant_id` (opcional si hay un solo comercio), `date_from` y `date_to` (`YYYY-MM-DD`). Si se omiten las fechas, el periodo es el mes en curso. El rango máximo es 366 días. Los días se calculan en la zona horaria de la compañía.

## Resumen

- Productos actuales: `total`, `active`, `inactive` (incluye desactivados).
- Pedidos del periodo por `store_state`.
- `pending_now`: cola actual (`reviewing`, `negotiating`, `ready_for_delivery`), sin recorte de fechas.
- Ingresos y ticket medio por moneda, sin pedidos cancelados (`amount_total_with_messaging`).
- Comparación con el periodo anterior de igual duración.
- Top 5 productos por cantidad vendida, sin cancelados.

## Serie

Un punto por día, con días vacíos en cero. Cada punto trae `order_count` e ingresos por moneda.

El JSON no incluye datos del cliente.
