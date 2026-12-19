# Punto 1: modelos y seguridad

Plan corto del ítem 1 de [`MUNICIPIOS_COMPANIA.md`](MUNICIPIOS_COMPANIA.md).

## Parte de la historia que cubre

El catálogo deja de ser global: cada municipio y barrio pertenece a una compañía, y el backend solo muestra los de las compañías del usuario.

## Alcance

- `company_id` en `order_bridge.municipality` y `order_bridge.neighborhood`.
- Unicidad por compañía; el barrio exige municipio de la misma compañía.
- `ir.rule` multi-compañía y ACL de escritura para Responsable Tienda Apk.
- Vistas con `company_id` en multi-compañía.
- Dominio de barrio en la tarifa de mensajería del comerciante.
- Versión `order_bridge` `19.0.1.14.0`.

## Fuera de este punto

Migración de datos, filtro de API, reglas de borrado, tests de aislamiento y docs de cliente.

## Decisiones e invariantes que aplica

- Todo municipio y barrio tiene `company_id`.
- Un barrio pertenece a un municipio de la misma compañía.
- Nombre de municipio único por compañía.
- Edición: Responsable Tienda Apk y administrador del sistema.
- Alta de compañía: lista vacía. No se toca `res.company.create`.

## Comprobación

- Actualizar el módulo y abrir Municipios/Barrios: cada registro nuevo nace con la compañía actual.
- `./own_modules/scripts/run_tests.sh order_bridge`
