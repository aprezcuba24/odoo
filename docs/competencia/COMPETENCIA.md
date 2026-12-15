# Plan general de competencia

Arquitectura del módulo para comparar precios de la competencia con el catálogo propio y el margen. Cada corrida la lanza el usuario y queda guardada como reporte histórico.

## Historia de usuario

- **Quién**: el personal de la compañía, en el backend de Odoo.
- **Necesidad**: cuando él lo decida, leer qué vende otra tienda, emparejarlo con un producto propio y comparar precios junto con el margen.
- **Por qué**: decidir si puede bajar su precio sin vender por debajo del costo, y poder volver más adelante a lo que vio en cada consulta.
- **Resultado observable**: elige un sitio y lanza una corrida a mano. Confirma equivalencias y ve, por producto, su precio, el del competidor, su costo y el margen que quedaría si igualara ese precio. Esa corrida queda como reporte y las siguientes no la borran.
- **Fuera de esta historia**: lanzar corridas solas o con horario, cambiar el precio solo, alertas, y publicar esto en la app.

## Cómo se trabaja

1. Al empezar un punto, escribir un plan corto en esta carpeta.
2. Implementar solo ese punto.
3. Revisar el código.
4. Marcar el ítem de la checklist.
5. Abrir el siguiente punto solo entonces.

No se implementa todo junto. Los planes individuales se crean al abrir cada punto; no anticiparlos.

## Lo que ya existe

- [`own_modules/`](../../own_modules/): addons propios. El path de producción ya incluye esta carpeta (`ODOO_ADDONS_PATH` en [`docker-entrypoint.sh`](../../docker-entrypoint.sh)). El módulo nuevo se instala ahí y el resto arranca sin él.
- `product.product` / `product.template`: catálogo, precio de venta (`list_price`, y `lst_price` en la variante) y costo (`standard_price`, dependiente de la compañía). Dueños del precio y del costo. Se leen; no se escriben.
- [`addons/sale_margin`](../../addons/sale_margin/models/sale_order_line.py): margen de la línea de pedido (`price_subtotal` contra `standard_price`). No sirve para comparar un catálogo ajeno. No se extiende.
- [`own_modules/order_bridge`](../../own_modules/order_bridge): tienda propia sobre `product.template`. No depende del módulo nuevo y no se modifica. El precio que ve el cliente de la tienda sale de `lst_price`.
- [`own_modules/merchant_store/models/product_template.py`](../../own_modules/merchant_store/models/product_template.py): productos de comerciantes (`merchant_id`). No son el catálogo propio. No se añade dependencia; si el campo existe, se excluyen.
- [`own_modules/bi_analytics`](../../own_modules/bi_analytics): rentabilidad de ventas confirmadas. No se toca. Esta comparación no es un reporte de ventas.
- [`own_modules/company_onboarding`](../../own_modules/company_onboarding): aislamiento por `company_id in company_ids` ([`company_onboarding_security.xml`](../../own_modules/company_onboarding/security/company_onboarding_security.xml)) y apps opcionales ([`optional_app_data.xml`](../../own_modules/company_onboarding/data/optional_app_data.xml)). Se reutiliza el mismo mecanismo (un registro de app opcional, como Comercios). La lógica de onboarding no cambia.
- Tests: [`own_modules/scripts/run_tests.sh`](../../own_modules/scripts/run_tests.sh).

## Dónde vive

Módulo nuevo [`own_modules/competitor_watch`](../../own_modules/competitor_watch), nombre visible **Competencia**. Depende de `product`. No depende de `order_bridge`, `merchant_store`, `bi_analytics` ni `sale_margin`.

Esos módulos siguen arrancando sin él. Él solo lee productos de la compañía activa. Con `company_onboarding`, es una app opcional apagada por defecto (`code`: `competitor_watch`). Sin ese módulo, basta instalarlo.

## Arquitectura

```mermaid
flowchart LR
  user[Usuario] -->|lanza a mano| site[Sitio]
  site --> adapter[Adaptador]
  adapter --> report[Reporte]
  report --> offer[Oferta]
  offer --> match[Equivalencia]
  product[product.product] --> match
  match --> compare[Comparacion]
  product --> compare
  compare --> report
```

- **Límites y dueño de datos**: `competitor_watch` posee el sitio, el reporte (la corrida), la oferta, la equivalencia y las cifras congeladas de esa comparación. `product.product` posee el precio y el costo vivos. Una corrida nueva no actualiza el reporte anterior.
- **Extensión vs creación**: se crea el módulo y sus modelos. Se añade un registro de app opcional en `company_onboarding`. No se heredan producto, pedido ni reportes.
- **Invariantes**:
  - Un código de adaptador, un adaptador. El sitio guarda ese código, la URL, si está activo y un mapa de metadatos (JSON) opaco para el núcleo. El núcleo no interpreta las claves; las declara el adaptador. El núcleo no sabe si ese adaptador lee HTML o repite las peticiones HTTP públicas que el frontend de esa tienda hace a su backend. Eso se decide al abrir el punto de ese sitio. Sin credenciales, tokens ni login en los metadatos.
  - No hay corrida automática ni cron. El personal lanza cada una cuando lo decide. Nada la repite solo.
  - La oferta es el resultado normalizado de esa corrida (nombre, precio, moneda, URL, identificador externo, código de barras si viene). Al lanzar otra vez se crea otro reporte; el anterior sigue igual, con sus ofertas.
  - Al confirmar la equivalencia en ese reporte se congelan el precio propio, el costo y los márgenes de ese momento. Reabrir el reporte muestra esas cifras, no las de hoy.
  - Emparejar es sugerir y confirmar. Código de barras o referencia interna iguales proponen la equivalencia; el nombre parecido solo sugiere. Sin confirmación del personal no hay comparación.
  - La comparación lee la variante (`product.product`): precio `lst_price` y costo `standard_price` de la compañía en el momento de confirmar, y los guarda en el reporte. Ahí quedan precio propio, precio competidor, costo, margen actual y margen si el precio propio bajara al del competidor. Costo vacío o cero no se guarda como margen del 100 %.
  - Moneda distinta: se muestran los dos precios y no se calcula el margen al precio ajeno. No hay conversor en estas fases.
  - Solo productos vendibles de la compañía, sin `merchant_id` cuando ese campo existe.
  - El módulo no escribe `list_price` ni `standard_price`.
  - Solo el catálogo público. Sin login, sin saltarse un acceso y sin un navegador en la imagen Docker. Si el sitio publica el catálogo por API, el adaptador hace esas mismas llamadas; si no, lee el HTML. Ninguna de las dos vías entra en estas fases.
- **Integraciones y contratos**: el adaptador recibe el sitio (metadatos incluidos) y devuelve ofertas normalizadas. Declara las claves de metadatos que necesita; el núcleo solo las persiste y las pasa. Si faltan claves marcadas como necesarias, el fallo queda en ese reporte. El registro de adaptadores vive en el módulo. Un adaptador de fixture (datos fijos, sin red) prueba el contrato y declara una lista vacía de metadatos. Cada sitio real será un adaptador nuevo, añadido como punto cuando se nombre el sitio; ahí se eligen el método (HTML o API pública del frontend) y las claves concretas.
- **Restricciones**: `company_id` obligatorio en sitio, reporte, oferta y equivalencia, con `ir.rule` por compañía. Cada lanzamiento es de un solo sitio y, si falla, el fallo queda en ese reporte. Railway sigue con el mismo contenedor; no se añade Playwright ni otro servicio. El lanzamiento no programa la siguiente corrida.
- **Para después**: un adaptador por sitio real (y, con él, si ese sitio se lee por HTML o por las peticiones de su frontend), alerta si el competidor baja de precio, gráfico de la serie histórica, y conversión de moneda. La serie ya queda guardada en los reportes; el gráfico y el método de cada sitio no se diseñan aquí.

## Decisiones cerradas

- **Módulo aparte, solo lectura del catálogo**: el precio y el costo ya están en `product.product`. Mezclar la lectura de otras tiendas en `order_bridge` o `bi_analytics` ataría la tienda y los reportes a cada sitio nuevo.
- **Un adaptador por sitio**: cambia la forma de leer cada tienda. Muchas veces no hace falta scrapear: se observan las peticiones que el frontend ya hace y el adaptador las repite. Si el catálogo solo está en el HTML, se lee la página. El núcleo solo conoce la oferta normalizada; el sitio elige el adaptador por código. El método concreto no se cierra hasta el punto de ese sitio.
- **Metadatos por adaptador**: cada adaptador puede exigir valores propios (identificador de tienda, ciudad, categoría, ruta extra u otros). El sitio los guarda en un mapa JSON; el núcleo no define ni interpreta las claves. Dos sitios pueden compartir adaptador y diferir en esos valores. El fixture no exige metadatos; las claves de un sitio real se nombran en el punto de ese sitio.
- **La lanza el usuario**: no hay horario ni repetición. Cada consulta existe porque alguien pulsó lanzar en ese momento.
- **El reporte se conserva**: sirve para analizar después. Las cifras de precio propio, costo y margen quedan en ese reporte. La equivalencia (qué producto propio corresponde a qué identificador externo) se reutiliza en la corrida siguiente; los números, no.
- **Equivalencia confirmada por una persona**: un nombre parecido no basta para decidir un precio. La sugerencia no confirma sola ni dispara otra corrida.
- **No baja el precio**: la pantalla sirve para analizar. El cambio de `list_price` sigue en el producto.
- **Catálogo propio de la compañía**: se excluyen productos de comerciante. La comparación es del negocio, no de un tercero.
- **Misma moneda o sin margen cruzado**: evitar un tipo de cambio inventado.
- **App opcional**: mismo patrón que Comercios, apagada hasta que la compañía la encienda.
- **Fixture antes que un sitio real**: el contrato se prueba sin red y sin elegir todavía la tienda competidora.

## Glosario

- **Sitio**: tienda competidora configurada (compañía, nombre, URL, código de adaptador, activo y mapa de metadatos).
- **Metadatos del sitio**: mapa JSON de valores que el adaptador de ese sitio necesita para leer el catálogo público. Opaco para el núcleo; sin credenciales.
- **Adaptador**: código de un sitio que devuelve ofertas normalizadas. Puede repetir las llamadas HTTP públicas de su frontend o leer el HTML. El núcleo no distingue el método. Declara las claves de metadatos que exige.
- **Corrida**: una ejecución del adaptador que el usuario lanzó, con fecha y estado. No se programa.
- **Reporte**: esa corrida conservada, con sus ofertas y la comparación congelada, para volver a abrirla.
- **Oferta**: un producto del competidor tal como quedó en ese reporte.
- **Equivalencia**: enlace entre una oferta y un `product.product`, sugerida o confirmada.
- **Margen al precio del competidor**: lo que quedaría de margen si el precio propio fuera el de la oferta, con el `standard_price` actual.

## Fuera de estas fases

Escribir precios, confirmar equivalencias solo, corridas programadas o repetidas solas, login en la tienda ajena, Playwright, alertas, gráficos sobre la serie, conversión de moneda, API para la app, y adaptadores de otros sitios reales. El de El Yerro ya entra (punto 7). Otros se agregan como puntos nuevos cuando se nombre el sitio. Los reportes históricos sí entran: sin ellos no hay serie que analizar después.

## Checklist

- [x] **0. Este documento.** `docs/competencia/COMPETENCIA.md`.
- [x] **1. Módulo vacío.** `competitor_watch` instalable, menú raíz, seguridad y app opcional por compañía. Sin modelos de negocio. El resto de los módulos no cambia su comportamiento. Plan: [`01-modulo-vacio.md`](01-modulo-vacio.md).
- [x] **2. Sitio.** Alta del sitio con compañía, nombre, URL, código de adaptador, activo y mapa de metadatos (sin esquema de claves aún). Regla multi-compañía. Listado y formulario solo en este módulo. Plan: [`02-sitio.md`](02-sitio.md).
- [x] **3. Corrida y ofertas.** El personal lanza la corrida a mano. Contrato del adaptador (incluye declaración de metadatos), registro, reporte y ofertas normalizadas. El contrato no elige HTML ni API. Una corrida nueva no borra las anteriores. Se prueba con el adaptador de fixture, que declara una lista vacía de metadatos. No toca productos propios. Plan: [`03-corrida-y-ofertas.md`](03-corrida-y-ofertas.md).
- [x] **4. Equivalencias.** Sugerencia por código de barras, referencia o nombre, y confirmación o rechazo del personal. Sin confirmación no hay comparación. La equivalencia se puede reutilizar en el reporte siguiente. Plan: [`04-equivalencias.md`](04-equivalencias.md).
- [x] **5. Comparación.** En el reporte: precio propio, precio competidor, costo, margen actual y margen si se iguala el precio ajeno, congelados en ese momento. Misma moneda. No escribe precios. Plan: [`05-comparacion.md`](05-comparacion.md).
- [x] **6. Pantalla de análisis.** Listado de reportes de la compañía, filtrable por sitio, para abrir uno pasado o el último y decidir si bajar el precio. Plan: [`06-pantalla-analisis.md`](06-pantalla-analisis.md).
- [x] **7. Adaptador El Yerro.** Un adaptador `elyerro` lee el catálogo público por REST (`/b/api/{business_slug}/home?view=full`). El negocio va en metadatos (`business_slug`); varios sitios pueden compartir el adaptador. Sin scrapear HTML. Plan: [`07-adaptador-elyerro.md`](07-adaptador-elyerro.md).

## Siguiente paso

El núcleo y el primer adaptador real (El Yerro) quedan hechos. Otros sitios se agregan como puntos nuevos cuando se nombren.
