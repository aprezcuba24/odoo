# Punto 3: API y validación

Plan corto del ítem 3 de [`MUNICIPIOS_COMPANIA.md`](MUNICIPIOS_COMPANIA.md).

## Parte de la historia que cubre

La app solo ve y puede guardar municipios y barrios de la compañía de la tienda.

## Alcance

- `GET /api/order_bridge/municipalities` filtra por `catalog_company`.
- Alta o cambio de dirección: ID activo y de la compañía del cliente.
- Si el parche no cambia municipio ni barrio, se aceptan los IDs ya guardados aunque estén inactivos.
- Endpoints de mensajería: barrio de otra compañía → 404.

## Fuera de este punto

Reglas de borrado, OpenAPI y guía de cliente.

## Decisiones e invariantes que aplica

- API de alta o cambio de dirección: ID existente, activo, de la compañía del cliente, barrio del municipio.
- Una dirección ya guardada puede seguir mostrando un barrio desactivado.
- Single-tenant: `catalog_company` sigue resolviendo la compañía principal.

## Comprobación

- `GET /municipalities` con slug A no lista municipios de B.
- `PUT /profile` con IDs de otra compañía responde 400.
