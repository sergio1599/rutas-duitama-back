# Catálogo histórico — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Plan aprobado en conversación; ejecución por tareas, revisión por tarea y revisión integrada. No nuevas confirmaciones para implementar.

**Goal:** Auditar 52 sentidos y hacer visible el catálogo histórico de 26 rutas, incluidos pendientes sin geometría.
**Architecture:** Backend offline exporta contrato común; recuperación de evidencia es explícita y separada. Frontend consume una copia local validada sin API.
**Tech Stack:** Python stdlib/pytest existentes; React19/TS6/Vite8/Leaflet1.9/Vitest5/Playwright existentes. No dependencias nuevas.
**Spec:** ../architecture/2026-10-04-catalogo-historico-design.md

## Global Constraints
- Fuente fija 3c09710127d387425898de578a0a91134b2f221e, 26 rutas/52 sentidos; bytes originales intactos.
- Operación actual unverified; sin paraderos inferidos ni geometría inventada.
- Todos los sentidos visibles; candidate solo con evidencia/hash/continuidad; needs_review sin archivo utilizable.
- Una instancia de mapa y una línea; retirada en loading/error/needs_review; respuesta antigua no reaparece.
- Catálogo/datos locales base-aware; sin GitHub desde navegador, sin credenciales ni precarga de geometrías.
- No merge/deploy; PR backend y frontend hacia main cuando red disponible.

## Review Focus
1. Sentido dañado no elimina otros del catálogo — Task1.
2. Evidencia ausente/incompatible/ambigua nunca se transforma en recorrido — Task1.
3. Catálogo/geometry SHA o identidad discrepantes se rechazan — Task2.
4. Cambiar candidato→pendiente durante request tardío limpia mapa/detalles — Task2.
5. E2E conserva dist y bloquea red, keyboard/mobile/subdirectorio — Task2.

## Contrato compartido
`catalog.json`: {schema_version:1, source:{repository,commit}, routes:[entry]}.
entry: {id:string (A1-1 etc), route_code:string (A1 etc), direction:1|2, from:string|null, to:string|null, operator:string|null, status:'candidate'|'needs_review', reasons:string[], source:{name:string,sha256:string|null,timestamp:string|null,license:string|null}, operational_validity:'unverified', geometry:{file:string,sha256:string}|null}.
Catálogo orden natural; nombres sin fuente inequívoca quedan null y UI usa 'Sin documentar'. reason codes estables con traducciones UI y fallback legible. Geometry.file es basename seguro `<id>-candidate.geojson`, no rutas/URLs arbitrarias. Derivados conservan formato provenance/properties A3. Fuente original commit es separado del commit de implementación backend.
Frontend `public/data/catalog/manifest.json`: {schema_version:1, backend:{repository,commit}, catalog_sha256:string}; catálogo copiado byte por byte del backend y SHA verificado por script. Archivo elegido valida identidad/procedencia/geometry hash contra catálogo. `HistoricalRoute` conserva from/to/operator legibles y fuente. `RouteId` dinámico validado por catálogo, no union A3 fija.

## Task 1: backend catálogo y evidencia

Estado: implementado y aprobado en revisión por tarea y revisión final (`8d70082`). Tras recuperar acceso de ejecución, la suite completa pasa con 212 pruebas y una omitida, incluidas las 39 del catálogo y los CLI antes bloqueados. Auditoría de 52 fuentes, 2 candidatas y 50 pendientes. No se ha ejecutado recuperación nueva de evidencia de OSM.
**Files:** Crear tools/route_catalog/{__init__,__main__,catalog,evidence}.py (separar responsabilidades si tamaño lo requiere), tests/route_catalog/, docs/data/historical-catalog.md, data/derived/catalog/. Modificar solo helpers A3 cuando necesario preservando CLI/regresiones.
**Interfaces:** `python -m tools.route_catalog audit --source DIR --output DIR --evidence FILE` (evidencia opcional); `python -m tools.route_catalog collect-evidence --source DIR --output DIR`. Evidence schema1/routes mapa IDs mismo contrato occurrences/provenance A3, subset permitido. Mantener A3 original íntegro.
- [x] RED pruebas metadatos consistentes/ambiguos,52inventario, fallos por sentido, missing/hashwrong evidence, repetidos/oneway/huecos, aislamiento destinos y antiguos resultados.
- [x] Implementar catálogo e informes por sentido/resumen, SHA256 de geometría exportada, pending con reasons sin archivo utilizable. Source malformada conserva hash/identity del filename y motivo, metadata null. Inventario solo filenames válidos de fuente, id consistente tags; discordancia ref se marca pendiente.
- [x] Collector stdlib urllib timeouts/reintentos acotados; consulta relación/history y elige última versión <= extracción; si no cubre exactamente los IDs originales no normalizar. Orientaciones solo cuando recorrido continuo inequívoco, roles forward/backward respetados. Fallos/bloqueos quedan registrados, no hacen auditoría dependiente de red. Evidencia guardada URLs/version/hash y snapshots; pruebas fixture sin red. No deducir orden de features.
- [x] Auditoría real offline con a3-order.json: inventario52, A3 reconstruido, resto pendiente si no hay evidencia adicional. No afirmar recuperación real de red cuando bloqueada. Source hashes antes/después, tests originales+ nuevos.
- [x] README/docs instrucciones ambos comandos/resultados/limitaciones; commit y revisión task1.

## Task 2: frontend catálogo integrado

Estado: implementado y aprobado en revisión por tarea y revisión final (`eab4420`). Verificación local final: 117 pruebas pasan; tipos, lint, verificador de datos y build estándar pasan. Los 12 escenarios Playwright pasan en escritorio y móvil, y se revisaron las capturas de A3-1 en ambos tamaños. El frontend referencia el commit funcional del backend `8d70082`.
**Files:** Modificar src/data/{types,routes,loadRoute}, hooks/useHistoricalRoute, App/components, verify-data script/tests/e2e/README; public/data/catalog/*; crear adaptador catálogo y tests según responsabilidad.
**Interfaces:** validar/cargar catalog primero; selección conoce entrada; `loadRoute` consume entrada candidate; hook distingue `needs_review` con entrada y reasons de loading/error/ready. Estado ready no puede referir otra selección. Map sigue recibiendo HistoricalRoute|null.
- [x] Copiar catálogo/geometry candidates exactos del commit backend task1 aprobado, manifest con commit+catalogsha; prueba coherencia/hash y no dependencia checkout hermano después de copiar.
- [x] RED contrato válido/null/desconocido/duplicados/hash/path inválido, ambos selectores orden natural, metadata null fallback, pendientes legibles/withoutfetch, A→B→A y candidate→pending tarda; catálogo ausente/error/reintento.
- [x] Implementar adaptador validado dinámico y dos controles nativos; cambiar ruta selecciona primer sentido orden1 luego2; arranqueA3-1 si existe o primer id; catálogo vacío estado claro sin mapa con línea. No buscar origen/destino en este incremento.
- [x] Preservar mapa/mobile/keyboard/atribución/aviso/base; E2E fixtures incluye ruta reconstruible noA3 y pendiente para cubrir dinámica aunque entrega offline solo2candidate. Fixtures prueban requests reales y adaptación, no mocks del hook.
- [x] Tests/types/lint/build/hash/E2E según sandbox, versiónNode24cached sin global install; npm ci offline cache si disponible; no fingir aprobación si EPERM/red bloquea. Docs contratos/source/backendlímites y commit/revisión Task2.

## Entrega

Implementación y revisión terminadas. La sesión recuperó acceso a red; ambos `origin/main` se comprobaron y se integraron en las ramas `feat/historical-catalog` sin cambios de producto ni conflictos. Se conserva el historial para mantener el commit backend fijado por el frontend. Las dos ramas se entregan mediante PR hacia main, conservando worktrees y evidencia; no se realiza merge ni despliegue.
Revisión integrada ambos rangos; checks finales apropiados una vez. PR dos ramas feat/historical-catalog contra main, requiere fetch/rebase sobre main remoto validado antes publicar; bases locales son commits implementados ya integrados porque red bloqueada. Conservar worktrees/evidencia. No publicar/merge si red bloqueada. Reportar límites exactos y siguiente comando para recuperar evidencias externas, sin hacer pasar todos los pendientes por reconstruidos.

Execution clarification: source.sha256=null is permitted only for unreadable needs_review inputs; candidates require valid SHA256. Audit source_commit is an optional explicit declaration; real export uses canonical Git archive bytes and supplies the pinned commit. Existing A3 evidence is preserved; new catalog-order evidence proves CRLF/LF content equivalence and binds canonical source hashes.
