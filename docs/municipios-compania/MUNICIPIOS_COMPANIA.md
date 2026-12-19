# Plan general de municipios y barrios por compañía

Cada compañía configura los municipios y barrios con los que trabaja. El catálogo global desaparece. Single-tenant usa el mismo modelo.

## Historia de usuario

- **Quién**: el responsable Tienda Apk de cada negocio.
- **Necesidad**: definir los municipios y barrios en los que trabaja su compañía.
- **Por qué**: hoy el nomenclador es único para toda la instancia; una tienda ve y usa las zonas de las demás.
- **Resultado observable**: el backend lista solo los municipios y barrios de la compañía; `GET /api/order_bridge/municipalities` devuelve solo los de esa tienda; un cliente no puede guardar una dirección con IDs de otra compañía; los datos actuales siguen ligados tras la migración.
- **Fuera de esta historia**: sembrar catálogo al crear una compañía nueva; tarifas de mensajería distintas; cambiar el contrato de IDs de la app más allá de filtrar por compañía.

## Cómo se trabaja

1. Al empezar un punto, escribir un plan corto en esta carpeta.
2. Implementar solo ese punto.
3. Revisar el código.
4. Marcar el ítem de la checklist.
5. Abrir el siguiente punto solo entonces.

No se implementa todo junto. Los planes individuales se crean al abrir cada punto; no anticiparlos.

## Lo que ya existe

- [`own_modules/order_bridge/models/municipality.py`](../../own_modules/order_bridge/models/municipality.py): modelos globales, `unique(name)`, borrado bloqueado si hay dirección o barrios. Se extiende con `company_id`.
- [`own_modules/order_bridge/controllers/municipalities.py`](../../own_modules/order_bridge/controllers/municipalities.py): lista todos los activos. `@api_access` ya resuelve `catalog_company`; el handler lo ignora.
- [`own_modules/order_bridge/controllers/banners.py`](../../own_modules/order_bridge/controllers/banners.py): patrón a reutilizar (`company_id` + `catalog_company`).
- [`own_modules/order_bridge/controllers/settings.py`](../../own_modules/order_bridge/controllers/settings.py): mismo patrón de compañía de catálogo.
- Direcciones e instantáneas en [`own_modules/order_bridge/models/partner_address.py`](../../own_modules/order_bridge/models/partner_address.py). La validación de IDs no mira compañía ni `active`.
- Tarifas en [`own_modules/merchant_store/models/messaging_price.py`](../../own_modules/merchant_store/models/messaging_price.py). El lookup del barrio en [`own_modules/merchant_store/controllers/merchants.py`](../../own_modules/merchant_store/controllers/merchants.py) es global.
- ACL actual en [`own_modules/order_bridge/security/ir.model.access.csv`](../../own_modules/order_bridge/security/ir.model.access.csv): solo `base.group_system` escribe. Sin `ir.rule`.
- Aislamiento de otros modelos: `company_id` + regla en [`own_modules/order_bridge/security/order_bridge_security.xml`](../../own_modules/order_bridge/security/order_bridge_security.xml).
- Migraciones existentes: `post-migrate.py` bajo [`own_modules/order_bridge/migrations/`](../../own_modules/order_bridge/migrations/).
- Alta de compañía en [`own_modules/order_bridge/models/res_company.py`](../../own_modules/order_bridge/models/res_company.py): crea datos generales y secuencia. No se toca para sembrar catálogo.
- Versiones actuales: `order_bridge` `19.0.1.13.0`, `merchant_store` `19.0.1.17.0`.

## Dónde vive

El catálogo vive en `order_bridge`. `merchant_store` depende de esos IDs para tarifas. `mcp_api` solo lee nombres e IDs ya guardados en la dirección del contacto. La tienda arranca sin `merchant_store`. Una compañía nueva no recibe municipios al crearse.

## Arquitectura

```mermaid
flowchart TD
  subgraph companyA [CompaniaA]
    MunA[MunicipiosA]
    BarA[BarriosA]
  end
  subgraph companyB [CompaniaB]
    MunB[MunicipiosB]
    BarB[BarriosB]
  end
  AppA[AppSlugA] --> MunA
  AppB[AppSlugB] --> MunB
  AddrA[DireccionClienteA] --> BarA
  SnapA[InstantaneaPedidoA] --> BarA
  FeeA[TarifaComercioA] --> BarA
```

- **Límites y dueño de datos**: `order_bridge.municipality` y `order_bridge.neighborhood` pertenecen a una compañía. El barrio hereda `company_id` del municipio.
- **Extensión vs creación**: se extienden los modelos actuales. No hay modelo de cobertura aparte.
- **Invariantes**:
  - Todo municipio y barrio tiene `company_id`.
  - Un barrio pertenece a un municipio de la misma compañía.
  - Nombre de municipio único por compañía. Nombre de barrio único por municipio.
  - Una dirección o tarifa solo apunta a IDs de su compañía.
  - Si hay datos relacionados, el registro se desactiva; no se borra.
- **Integraciones y contratos**: la API sigue devolviendo IDs. Tras la migración los IDs cambian; la app debe volver a pedir `GET /municipalities`. Perfil e instantáneas se remapean en servidor.
- **Restricciones**: `ir.rule` por `company_ids`. La API pública filtra por `catalog_company` o por la compañía del dispositivo. Single-tenant usa la misma regla con una sola compañía.
- **Para después**: copiar un catálogo plantilla al onboarding; impedir pedidos a barrios desactivados ya guardados; cobertura distinta por comerciante.

## Decisiones cerradas

- **Edición**: Responsable Tienda Apk y administrador del sistema pueden crear, editar y borrar los de su compañía. Usuario Tienda Apk solo lee. Así el negocio configura su zona sin ser admin de la instancia.
- **Alta de compañía**: lista vacía. No se copia nada en `res.company.create` ni en el wizard de onboarding.
- **Migración**: copiar el catálogo actual a todas las compañías existentes; reasignar FKs; borrar los registros globales originales. Los IDs cambian.
- **Remapeo de FKs**:
  - `order_bridge.partner_address` según `partner_id.company_id` (si falta, compañía principal).
  - `order_bridge.order_address_snapshot` según `sale_order_id.company_id`.
  - `merchant_store.messaging_price` según `merchant_id.company_id` (si el módulo está instalado).
  - Recalcular `res.partner.order_bridge_municipality_id` y `order_bridge_neighborhood_id`.
- **Uso relacionado**: si el municipio o barrio está en una dirección, una instantánea, una tarifa de mensajería, o el municipio aún tiene barrios, no se puede borrar; solo desactivar (`active=False`).
- **API de alta o cambio de dirección**: el ID debe existir, estar activo, pertenecer a la compañía del cliente y el barrio al municipio. Una dirección ya guardada puede seguir mostrando un barrio desactivado. Si el parche no cambia municipio ni barrio, se aceptan los IDs ya guardados aunque estén inactivos.
- **Single-tenant**: mismo código. La migración copia una vez a cada compañía existente.
- **Permisos de menú**: siguen visibles para el comercial; la escritura la marca el ACL.

## Glosario

- **Catálogo de cobertura**: municipios y barrios de una compañía, usados en direcciones de entrega.
- **Registro global**: municipio o barrio anterior a esta funcionalidad, sin `company_id`.

## Fuera de estas fases

- Copiar catálogo al onboarding de una compañía nueva.
- Impedir pedidos a barrios desactivados ya guardados en el perfil.
- Zonas de cobertura distintas por comerciante (siguen las tarifas por barrio).

## Checklist

- [x] **0. Este documento.** [`MUNICIPIOS_COMPANIA.md`](MUNICIPIOS_COMPANIA.md).
- [x] **1. Modelos y seguridad.** `company_id`, constraints, `ir.rule`, ACL de manager, vistas con compañía, default `env.company`. Plan: [`01-modelos-seguridad.md`](01-modelos-seguridad.md).
- [x] **2. Migración.** Copiar el catálogo a cada compañía, remapear FKs y eliminar los globales. Plan: [`02-migracion.md`](02-migracion.md).
- [x] **3. API y validación.** Filtrar `GET /municipalities`; validar compañía y `active` en perfil y registro; comercios: barrio de la misma compañía. Plan: [`03-api-validacion.md`](03-api-validacion.md).
- [x] **4. Borrado y desactivación.** Unlink solo si no hay datos relacionados; el mensaje indica desactivar. Plan: [`04-borrado-desactivacion.md`](04-borrado-desactivacion.md).
- [x] **5. Tests, OpenAPI y docs.** Aislamiento multi-company, single-tenant, migración, guía cliente y OpenAPI. Plan: [`05-tests-docs.md`](05-tests-docs.md).

## Siguiente paso

La funcionalidad de esta historia está cerrada.
