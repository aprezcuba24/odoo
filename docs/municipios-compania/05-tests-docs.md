# Punto 5: tests, OpenAPI y docs

Plan corto del ítem 5 de [`MUNICIPIOS_COMPANIA.md`](MUNICIPIOS_COMPANIA.md).

## Parte de la historia que cubre

Comprobar el aislamiento por compañía y dejar la documentación alineada con el catálogo propio de cada negocio.

## Alcance

- Tests de aislamiento backend y API, unlink vs desactivar, y migración/remap.
- Ajustar tests de comercios para crear municipios de la compañía del cliente.
- OpenAPI de `order_bridge` y guía cliente.
- Checklist multi-company si menciona el nomenclador.

## Fuera de este punto

Nada de esta historia queda pendiente.

## Decisiones e invariantes que aplica

- Single-tenant y multi-company usan el mismo código.
- Tras la migración los IDs cambian; perfil e instantáneas se remapean.

## Comprobación

- `./own_modules/scripts/run_tests.sh order_bridge merchant_store mcp_api`
