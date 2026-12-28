# Punto 5: variantes

Plan corto del ítem 5 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El responsable, ya autenticado con la clave `merchant_store_admin`, gestiona variantes de los productos de sus comercios: lista y crea atributos y valores compartidos, los asigna al producto como en el formulario de Comercios, y ve las variantes que Odoo genera.

## Alcance

- ACL de escritura mínima para `group_merchant_store_api`: `product.attribute` y `product.attribute.value` con lectura y creación; `product.template.attribute.line`, `product.template.attribute.value` y `product.template.attribute.exclusion` con lectura, escritura, creación y borrado.
- `ir.rule` de grupo API en líneas, valores de plantilla y exclusiones, filtrando por `product_tmpl_id.merchant_id` de comercios asignados.
- Rutas `/api/merchant_store/admin/` con Bearer de alcance admin, puerta de Comercios y resolución de `merchant_id` del punto 4:
  - `GET /attributes`: lista atributos con `create_variant=always` y sus valores. No expone productos relacionados.
  - `POST /attributes`: crea atributo (`name`, `display_type` opcional). Fuerza `create_variant=always`.
  - `POST /attributes/{id}/values`: crea valor (`name`, `html_color` opcional).
  - El detalle de producto incluye `attribute_lines` y las variantes generadas.
  - `PUT /products/{id}/attributes`: sustituye el juego de líneas. Odoo regenera variantes. Solo atributos `always`. Valores que no pertenecen al atributo: 400.
  - `GET /products/{id}/variants`: lista variantes, incluidas archivadas.
  - `PATCH /products/{id}/variants/{variant_id}`: `image_variant_1920`. Precio de variante solo lectura.
- Operaciones con el `env` del usuario autenticado. Imagen de variante con adjunto y hook S3 existente.
- Esquemas Pydantic, tests HTTP de este punto, versión de `merchant_store`.

## Fuera de este punto

Escritura de `list_price`, extra de variante y `price_currency_id` (punto 6). Pedidos (punto 7). OpenAPI de administración y prompt (punto 8). Pruebas de aislamiento globales (punto 9). Editar o borrar el catálogo compartido de atributos. Exclusiones de combinación. Atributos `dynamic` o `no_variant`. Rutas de cliente, checkout, Tienda Apk, stock y cambio de estado de pedido.

## Decisiones e invariantes que aplica

- Todo en `merchant_store`; prefijo, auth y grupo distintos de la API de cliente.
- Atributos: se reutiliza `product.attribute` compartido del menú Comercios. La API lista y puede crear atributos y valores.
- Varios comercios por cuenta, con comercio implícito si solo hay uno. Un comercio no asignado responde 404.
- Solo productos y variantes de comercios asignados y de la misma `company_id`.
- Operaciones de negocio con el `env` del usuario autenticado, para que las `ir.rule` apliquen.
- Imágenes: `fields.Image` con adjunto, descubiertas por el hook S3 existente.
- Precios de plantilla y extra de variante quedan en solo lectura hasta el punto 6.
- Tenancy: la compañía sale del usuario. Si Comercios está apagado, 404.

## Comprobación

- Login + Bearer: listar atributos, crear atributo y valor, asignar líneas a un producto del comercio, ver las variantes generadas y poner imagen en una variante.
- El catálogo de cliente muestra esas variantes agrupadas.
- Un comercio: `merchant_id` omitido funciona. Varios: falta `merchant_id` → 400. Producto o variante ajenos → 404.
- Atributo `no_variant` o valor de otro atributo: 400.
- Bearer de dispositivo o sin clave: 401. Comercios apagado: 404.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiVariants'`
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiProducts'`
- `./own_modules/scripts/run_tests.sh merchant_store`
