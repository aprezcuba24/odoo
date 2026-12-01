# Adaptar la app a precios multi-moneda

Contrato OpenAPI 3.1:

- Tienda Apk: `GET /order_bridge/static/openapi.json` (`own_modules/order_bridge/docs/openapi.json`)
- Comercios: `GET /merchant_store/static/openapi.json` (`own_modules/merchant_store/docs/openapi.json`)

## Catálogo con moneda por producto

- Tanto `GET /api/order_bridge/products` (y `.../products/{id}`) como `GET /api/merchant_store/products` (y `.../products/{id}`) devuelven ahora `currency` (código ISO, p. ej. `"CUP"`, `"USD"`) junto a `list_price`, tanto en la fila del producto como en cada elemento de `variants`.
- Muestra siempre `list_price` con su `currency` tal como viene del servidor. No conviertas el catálogo para listarlo.
- Si un producto no tiene moneda explícita en Odoo, el servidor devuelve la moneda de la compañía.

## El carrito sigue en la app

El servidor no parte el carrito por moneda. La app decide cómo agrupar y mostrar antes de confirmar, según el método de pago elegido:

### 1. Sin pasarela (`payment_method: "offline"`, por defecto)

- Agrupa el carrito por vendedor (tienda o comerciante) y por `currency`.
- Muestra cada parte por separado con su moneda y su monto (p. ej. `10 CUP` y `400 USD`). No sumes importes de monedas distintas.
- Envía cada parte en su propia llamada, con líneas de **una sola moneda**. Si una llamada mezcla monedas, el servidor responde `400` (`validation`) y no crea ninguna orden.
- **Tienda**: un `POST /api/order_bridge/orders` por cada moneda, con `client_order_id` distinto por moneda y `payment_method: "offline"` (o sin enviarlo). La respuesta incluye `currency` y el mismo monto del catálogo. Reutiliza el mismo `client_order_id` en reintentos.
- **Comercios**: un `POST /api/merchant_store/checkouts` por cada moneda, con `client_checkout_id` distinto por moneda. Dentro de cada llamada, el servidor sigue creando una suborden por comerciante, todas en esa moneda.
- **Mensajería en comercios**: se muestra y se cobra **una sola vez por comerciante** (no una vez por moneda). Envía `include_messaging_fee: true` (valor por defecto) solo en una de las partes de ese comerciante y `include_messaging_fee: false` en las partes adicionales del mismo comerciante en otras monedas.

### 2. Con pasarela (`payment_method: "gateway"`)

- Antes de confirmar, consulta `GET /api/order_bridge/checkout-currency` (Bearer):
  ```json
  {
    "company_currency": "CUP",
    "gateway_currency": "USD",
    "factors": {
      "USD": 1.0,
      "CUP": 0.0025
    }
  }
  ```
- Si una moneda del carrito no aparece en `factors`, falta la tasa de cambio en Odoo y esa parte no se puede pagar con pasarela.
- Convierte todos los precios del carrito a `gateway_currency` multiplicando `list_price * factors[currency]` y muestra un **único total** en `gateway_currency`, dejando claro al usuario que el cobro con tarjeta se hace en esa moneda.
- Envía el carrito como en el flujo normal, sin partir por moneda (las líneas pueden mezclar monedas de catálogo), generando un único `client_purchase_id` (UUID) compartido entre ambas llamadas:
  1. **Tienda** (si hay productos propios): un solo `POST /api/order_bridge/orders` con `payment_method: "gateway"` y `client_purchase_id`.
  2. **Comercios** (si hay productos de comercios): un solo `POST /api/merchant_store/checkouts` con `payment_method: "gateway"` y el mismo `client_purchase_id`.
- El servidor guarda las órdenes ya en `gateway_currency`, con los `price_unit` calculados por la tarifa de Odoo. Tras crearlas, usa los `amount_total` (y `messaging_fee` en comercios) devueltos por el servidor, que mandan sobre la vista previa.
- Abre un **único cobro** para toda la compra:
  - `POST /api/order_bridge/purchases/{client_purchase_id}/payments/stripe` → devuelve `client_secret`, `publishable_key`, `amount` (suma de tienda + comercios + mensajería) y `currency`.
  - Confirma el pago con el SDK de Stripe usando ese `client_secret`.
  - Consulta el estado con `GET /api/order_bridge/purchases/{client_purchase_id}/payments/stripe`.
  - No llames a `POST /api/order_bridge/orders/{id}/payments/stripe` para pedidos que tienen `client_purchase_id`: ese endpoint responde `400`.

## Historial de órdenes

- El historial (`GET /api/merchant_store/purchases` o `GET /api/order_bridge/orders`) sigue siendo una orden por fila, cada una con su `currency`.
- En órdenes sin pasarela, `currency` es la moneda del producto; en órdenes con pasarela, `currency` es `gateway_currency` y cada línea trae su `price_unit` ya convertido.
