# Punto 3: Corrida y ofertas

Plan corto del ítem 3 de [`COMPETENCIA.md`](COMPETENCIA.md).

## Parte de la historia que cubre

El personal elige un sitio y lanza una corrida a mano. El resultado queda como reporte con ofertas normalizadas. Una segunda corrida crea otro reporte y no modifica el anterior. Todavía no hay equivalencias ni comparación de margen.

## Alcance

- Contrato y registro Python en `own_modules/competitor_watch/adapters/` (no es un modelo Odoo). Un código, un adaptador. `fetch_offers(site)` devuelve ofertas normalizadas. El adaptador declara `required_metadata_keys`. El núcleo no interpreta las claves y no elige HTML ni API.
- Adaptador `fixture`: lista fija de dos ofertas, `required_metadata_keys` vacío, sin red. Metadatos de más no impiden la corrida.
- Modelos nuevos:
  - `competitor_watch.report`: compañía copiada del sitio al lanzar, sitio (`ondelete='restrict'`), nombre, fecha, usuario, estado `done` o `failed`, mensaje de error, ofertas. Una corrida nueva no toca reportes anteriores.
  - `competitor_watch.offer`: reporte, compañía almacenada, nombre, precio (`Float` 16,4), moneda (código ISO en `Char`, recortado y en mayúsculas), URL, identificador externo, código de barras opcional. El identificador externo es único dentro del reporte.
- Lanzamiento síncrono desde el sitio (`action_launch`), un sitio por llamada. Sin cron.
  - Sitio inactivo: `UserError` y no se crea reporte. El botón no se muestra si `active` es falso.
  - Código desconocido, claves exigidas ausentes o en blanco, excepción del adaptador o payload inválido (nombre, precio negativo o no numérico, moneda o identificador externo vacíos, identificadores repetidos): el reporte queda en `failed`, con el mensaje, y sin ofertas. No se relanza la excepción, para que el fallo permanezca guardado.
  - Lista vacía de ofertas válidas: `done` con cero ofertas.
- El formulario del sitio gana el botón **Lanzar corrida** y un stat button **Corridas** que abre los reportes de ese sitio (lista y formulario sin alta manual). No hay menú de análisis ni filtro para decidir el precio: eso es el punto 6.
- `ir.rule` por compañía en reporte y oferta. Accesos como el sitio: Usuario crea y escribe, sin unlink; Responsable y system con unlink. Las ofertas se crean en la corrida; en la vista van solo lectura.
- Versión del módulo a `19.0.1.2.0`. Sigue dependiendo solo de `product`.

Ofertas del fixture, fijas: Arroz 1 kg (`fix-arroz`, 1.50 CUP, con código de barras) y Aceite 1 L (`fix-aceite`, 3.25 CUP, sin código de barras).

## Fuera de este punto

Equivalencias, comparación de margen, pantalla de análisis filtrable por sitio, cron, red, Playwright, login y cualquier adaptador de un sitio real. No se escribe `list_price` ni `standard_price`. No se modifican `order_bridge`, `merchant_store`, `bi_analytics`, `sale_margin` ni la lógica de `company_onboarding` (el menú raíz ya oculta a los hijos).

## Decisiones e invariantes que aplica

- El adaptador recibe el sitio, metadatos incluidos, y devuelve ofertas normalizadas. Declara las claves que exige. Si faltan, el fallo queda en ese reporte.
- El registro vive en el módulo. El fixture declara una lista vacía de metadatos y no usa red.
- No hay corrida automática ni cron. Cada lanzamiento es de un solo sitio.
- Al lanzar otra vez se crea otro reporte; el anterior sigue igual, con sus ofertas.
- `company_id` obligatorio en reporte y oferta, con `ir.rule` por compañía.
- Sin credenciales en los metadatos. El núcleo no los interpreta.
- El módulo no escribe precios ni costo del producto.
- El fallo de contrato se persiste (no se hace `raise` después de crear el reporte); el sitio inactivo ni siquiera inicia la corrida; la moneda se guarda como código, sin `res.currency` ni conversor; el historial de un sitio se ve en ese sitio, y el listado de análisis queda para el punto 6.

## Comprobación

- Fixture: reporte `done` con las dos ofertas; una segunda corrida no cambia la primera.
- Código desconocido, clave exigida ausente, excepción y payload inválido: reporte `failed`, cero ofertas, reporte anterior intacto. Un adaptador de test (registrado y dado de baja en el test) cubre claves y excepciones; el fixture no.
- Sitio inactivo: error y cero reportes. Aislamiento por compañía. Usuario sin grupo no lee. No hay `ir.cron` de este módulo. Un producto de prueba conserva `list_price` y `standard_price`.
- `./own_modules/scripts/run_tests.sh competitor_watch`
- `./own_modules/scripts/run_tests.sh company_onboarding`
