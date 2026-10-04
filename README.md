# Rutas Duitama — Backend

Backend del planificador de transporte público urbano de Duitama, Boyacá.

El usuario elige origen y destino; el sistema buscará recorridos de buseta, caminatas y hasta un transbordo. El abordaje y descenso son flexibles a lo largo del recorrido, con paraderos opcionales y restricciones conocidas de acceso y detención.

## Estado

Repositorio inicial de diseño y planificación. La API, base de datos y herramientas de auditoría todavía no están implementadas. No hay un despliegue activo.

## Documentación

- [Arquitectura](docs/superpowers/specs/2026-10-03-rutas-duitama-design.md)
- [Plan del piloto A3](docs/superpowers/plans/2026-10-03-piloto-a3.md)
- [Frontend React + Vite](https://github.com/sergio1599/rutas-duitama-front)

Este repositorio es la fuente canónica de la arquitectura compartida y del plan de auditoría. Stack propuesto: Python, FastAPI, PostgreSQL + PostGIS y pytest. El primer incremento auditará A3 antes de utilizar sus recorridos para recomendaciones.

## Datos

Fuente histórica: https://github.com/jhergon/jhergon.github.io, commit `3c09710127d387425898de578a0a91134b2f221e`. Los GeoJSON declaran procedencia OpenStreetMap y ODbL. La copia consultada se conserva fuera de este repositorio como `../referencia-duitamap`; no está vendorizada aquí.

Los datos de 2016 requieren verificar vigencia, orden y orientación. Los puntos incluidos no se consideran automáticamente paraderos. La licencia de esos datos no se extiende automáticamente al código de este proyecto.

## Trabajo y contratos

Trabajar en ramas por tarea y abrir pull requests hacia `main`. Cada cambio debe indicar alcance y comprobaciones realizadas. Cuando exista código ejecutable se incorporarán pruebas y CI; actualmente no hay checks automáticos configurados ni protección de rama.

El contrato HTTP se documentará mediante OpenAPI desde este backend. Los cambios incompatibles deben coordinarse con frontend y versionarse explícitamente. Credenciales y variables de entorno locales no se suben al repositorio.

La implementación usará agentes con tareas delimitadas: un agente implementa, otro revisa y el coordinador integra resultados y valida los contratos entre tareas.
