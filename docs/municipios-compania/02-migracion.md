# Punto 2: migración

Plan corto del ítem 2 de [`MUNICIPIOS_COMPANIA.md`](MUNICIPIOS_COMPANIA.md).

## Parte de la historia que cubre

Los municipios y barrios que ya existen se copian a cada compañía registrada. Direcciones, instantáneas y tarifas pasan a los IDs de su compañía.

## Alcance

- `pre-migrate`: columna `company_id` nullable y quitar el unique global de nombre.
- `post-migrate` en `19.0.1.14.0`: copiar por compañía, remapear FKs, borrar globales, exigir `company_id`.
- Recalcular municipio y barrio almacenados en `res.partner`.
- Script idempotente si ya no quedan filas sin compañía.

## Fuera de este punto

Filtro de API, reglas nuevas de borrado, tests HTTP y docs de cliente.

## Decisiones e invariantes que aplica

- Copiar el catálogo actual a todas las compañías existentes.
- Remapeo: dirección por compañía del partner; instantánea por compañía del pedido; tarifa por compañía del comerciante.
- Single-tenant: una copia a cada compañía existente.

## Comprobación

- Tras `-u order_bridge`, no quedan municipios ni barrios sin `company_id`.
- Cada compañía tiene una copia de cada nombre que existía.
- Las direcciones apuntan a IDs de la compañía del contacto.
