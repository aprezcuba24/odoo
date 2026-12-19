# Punto 4: borrado y desactivación

Plan corto del ítem 4 de [`MUNICIPIOS_COMPANIA.md`](MUNICIPIOS_COMPANIA.md).

## Parte de la historia que cubre

Si un municipio o barrio ya se usó, el negocio solo puede desactivarlo.

## Alcance

- Bloquear el borrado si hay dirección, instantánea, tarifa de mensajería o barrios.
- El error indica que se puede desactivar.
- Desactivar (`active=False`) sigue permitido.

## Fuera de este punto

Tests de aislamiento, OpenAPI y guía de cliente.

## Decisiones e invariantes que aplica

- Uso relacionado: no se borra; solo se desactiva.

## Comprobación

- Un municipio sin uso se borra.
- Un barrio asignado a una dirección no se borra y sí se archiva.
