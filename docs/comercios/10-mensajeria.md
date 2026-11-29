# Punto 10: mensajería por barrio en comercios

Plan corto del ítem 10 de [`COMERCIOS.md`](COMERCIOS.md). Cobro de mensajería por barrio solo para comercios; Tienda Apk (`order_bridge`) no cambia.

## Alcance

- Modelo `merchant_store.messaging_price`: tarifa por `(merchant_id, neighborhood_id)` con `price >= 0`, `company_id` relacionado y almacenado (regla multi-compañía), `currency_id` relacionado.
- Pestaña **Mensajería** en el formulario del comerciante con barrio, municipio (solo lectura) y precio.
- Campo `messaging_fee` (`Monetary`, default `0`) en `sale.order`, congelado al guardar la instantánea de dirección del cliente (si falta dirección, barrio o tarifa, queda en `0`). No modifica `amount_total`.
- Endpoints con Bearer del dispositivo y aislamiento por compañía:
  - `GET /api/merchant_store/messaging-prices?neighborhood_id=`
  - `GET /api/merchant_store/merchants/<merchant_id>/messaging-price?neighborhood_id=`
- `messaging_fee` en `MerchantOrderSummary` (checkout, `/orders`, `/orders/<id>`, `/purchases`).
- OpenAPI regenerado (`docs/openapi.json` y `static/openapi.json`) y [`prompt-app.md`](prompt-app.md) actualizado.
- Versión `merchant_store` `19.0.1.10.0`.

## Comprobación

- `./own_modules/scripts/run_tests.sh merchant_store`
