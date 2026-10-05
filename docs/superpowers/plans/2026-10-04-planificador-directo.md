# Planificador directo — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Método previamente elegido: agentes por tareas con revisión independiente. Diseño aprobado; este plan espera revisión del usuario antes de implementar.

**Goal:** Buscar hasta tres viajes con una sola buseta entre puntos elegidos por texto o mapa, con caminatas calculadas y trazados históricos auditados.

**Architecture:** API Python separada del frontend React. Catálogo validado en memoria, núcleo geométrico puro y adaptadores independientes de lugares y caminatas. La interfaz mantiene el explorador estático, sin depender de la API para consultar rutas.

**Tech Stack:** Python 3.10/3.13, pytest, FastAPI/Pydantic, HTTPX y Uvicorn; React/TypeScript/Vite/React Leaflet/Vitest/Playwright existentes. Resolver versiones estables compatibles con ambas versiones de Python al ejecutar Task 1 y fijar las versiones exactas probadas en el extra `api`; no actualizar dependencias frontend sin necesidad.

**Spec:** ../specs/2026-10-04-planificador-directo-design.md

## Global Constraints

- 26 rutas y 52 sentidos; catálogo SHA256 `25b86d8364f25f4867ba35e9ac917b7150cf23212d546025e9427da8f0729c68`. No regenerar geometrías históricas.
- Validación operativa actual al final. `operational_validity`, `stopping_validity` y `access_validity` siguen `unverified`.
- Sin transbordos, PostGIS, cuentas, tiempos, tarifas, despliegue ni merge automático.
- Caminata por extremo 300/500/800 m, inicial 500; seis candidatos por extremo y patrón, doce pares globales, dos por sentido, 24 solicitudes peatonales, concurrencia cuatro, deadline global 30 s.
- Bus mínimo 25 m; origen/destino a menos de 25 m producen estado explícito; separación peatonal/patrón máxima 15 m, representada como incertidumbre, sin conector transitable inventado.
- Máximo tres alternativas, una por sentido, orden caminata total/distancia de bus/claves estables; sin decir «más rápida».
- Sugerencias textuales de 3–120 caracteres tras 400 ms, máximo cinco lugares, usando search; selección seguida de confirmación explícita.
- Caché acotada en memoria cinco minutos; claves solo backend. No logs de puntos, direcciones, cuerpos ni URLs con claves.
- Un mapa persistente; cambios de entradas retiran resultados y cancelan consultas; respuestas tardías no restauran capas.
- Pruebas y fixtures sin red externa; modo real necesita proveedor configurado y comprobado, sin fallback geométrico ni resultados sintéticos.

## Review Focus

1. Coordenadas iguales en dos vueltas: no colapsar ocurrencias ni permitir descenso anterior al abordaje — Task 2/3.
2. Proveedor devuelve camino invertido, infinito o alejado: rechazarlo; no dibujar conexión inventada — Task 4/5.
3. Presupuesto o proveedor falla sin alternativas: distinguir búsqueda limitada de error y ausencia de transporte — Task 3/5.
4. Cambio A→B→A durante geocodificación o viaje: no restaurar resultados ni marcadores anteriores — Task 6/7.
5. API caída o catálogo backend/frontend distinto: explorador sigue funcionando; itinerarios incompatibles se rechazan — Task 5/6/8.

## Organización, bases y límites de tareas

Bases integradas verificadas: backend `39d8ca1` y frontend `c42167f`. El diseño/plan viven en rama backend `docs/direct-planner-design`; el plan y spec se copian exactamente al frontend para que viajen con ambos PR. Preparar las ramas de implementación desde estos documentos y las bases integradas, manteniendo las vistas previas existentes intactas. Aplicar `using-git-worktrees` al comenzar ejecución y reutilizar aislamiento adecuado; no crear repositorios remotos nuevos.

Backend: `rutas_duitama/domain.py` tipos inmutables; `catalog.py` carga verificada; `geometry.py` posiciones/recortes; `planner.py` búsqueda y presupuesto; `providers/base.py` protocolos; `providers/ors.py` HTTP; `providers/cache.py` TTL; `settings.py` configuración; `api/schemas.py` contrato HTTP; `api/app.py` ensamblado y endpoints. Cada módulo tendrá sus tests en `tests/planner/` o `tests/api/`. Las herramientas `tools/` siguen funcionando sin el extra API.

Frontend: `src/planner/types.ts`, `client.ts`, `state.ts`, `usePlanner.ts`, `PlaceInput.tsx`, `JourneyForm.tsx`, `JourneyResults.tsx` y `Planner.module.css`. El mapa existente añade `src/map/PlannerLayers.tsx`; App coordina modos y datos propios del producto. No propagar objetos Leaflet al estado de aplicación.

Tareas 1→2→3 y 1→4 convergen en 5. Frontend 6 parte del contrato de 1, 7 depende de 6 y 8 integra todo. Pueden trabajar en paralelo proveedores y geometría, y frontend tras fijar contrato; ningún agente comparte archivos de otro agente en curso. Revisión por tarea y revisión de ambas ramas al terminar.

## Contrato común que fija Task 1

Tipos de dominio en Python como dataclasses inmutables, sin FastAPI: `Point(lat: float, lon: float)`; `Position(segment_index: int, fraction: float, distance_m: float, point: Point)`; `Pattern(id, route_code, direction, operator: str|None, points: tuple[Point,...], cumulative_m: tuple[float,...], source_sha256, geometry_sha256)`; `StopRule(pattern_id, start_m, end_m, boarding_prohibited, alighting_prohibited)`; `Walk(points: tuple[Point,...], distance_m, provider)`; `Place(id, label, point)`; `DirectQuery(origin, destination, max_walk_m)`.

`CandidatePair(pattern_id, boarding: Position, alighting: Position, lower_walk_m: float)` y `JourneyAlternative(id, pattern_id, route_code, direction, operator, boarding, alighting, walk_in, bus_points, bus_distance_m, walk_out, boarding_gap_m, alighting_gap_m, source_sha256, geometry_sha256)` completan el dominio. `CatalogSnapshot(patterns, catalog_sha256, source_commit, coverage)` encapsula la versión y sobre de cobertura. `PlanResult(outcome, alternatives, search_limited, provider_incomplete)` tiene outcome `ready | no_direct | outside_coverage | points_too_close`.

HTTP usa puntos nombrados `{lat,lon}` y geometrías GeoJSON `[lon,lat]`. Cada alternativa serializa los tipos anteriores como `id`, `pattern_id`, `route_code`, `direction`, `operator`, `boarding`, `alighting` y `legs` de exactamente tres tramos `walk/bus/walk`. Un punto sugerido incluye `kind: suggested`, `position`, `gap_m` y `walking_endpoint`. Cada tramo incluye `kind`, `distance_m`, `geometry` y `provenance`; bus referencia patrón y hashes; caminata referencia proveedor. Incluye los tres estados `unverified` y ningún tiempo. Respuesta raíz: `{schema_version:1, catalog:{sha256,source_commit}, outcome, alternatives, search_limited, provider_incomplete, operational_validity:unverified}`. Error: `{code,message}` sin entradas ni detalles secretos.

Health: `{status:ready, catalog:{sha256,source_commit}, providers:{places:boolean,walking:boolean}}`. Places request `{query}`; response `{schema_version:1,places:[{id,label,point}]}`. Direct request `{origin,destination,max_walk_m}`. HTTP 422 `invalid_input`, 503 `provider_unavailable`, 504 `planning_timeout`; outcomes de búsqueda válida usan 200. OpenAPI y un ejemplo por outcome/error se guardan en `docs/contracts/direct-planner-v1/` de ambos repositorios.

### Task 1: dominio, catálogo verificado y contrato

**Files:** crear `rutas_duitama/{__init__,domain,catalog,settings}.py`, `rutas_duitama/providers/{__init__,base}.py`, `rutas_duitama/api/{__init__,schemas}.py`, `tests/planner/test_catalog.py`, `tests/api/test_schemas.py`; modificar `pyproject.toml`, `.github/workflows/tests.yml`; crear `.env.example`, `docs/contracts/direct-planner-v1/examples.json`.

**Interfaces:** `load_catalog(directory: Path) -> CatalogSnapshot`; `Settings.from_env() -> Settings`. `WalkingProvider.walk(start: Point, end: Point) -> Awaitable[Walk]` y `PlacesProvider.search(query: str, coverage) -> Awaitable[tuple[Place,...]]` como Protocols. `ProviderError(kind)` distingue `unconfigured | unavailable | timeout | no_path | invalid_response`. Firmas y nombres del contrato anterior compartidos desde esta tarea.

- [ ] Escribir tests `test_all_52_hashes_and_identities`, `test_corrupt_candidate_prevents_startup`, `test_schema_rejects_nan_infinity_and_extra_fields`, `test_walk_limit_is_literal`, `test_response_has_no_time_or_secret`: afirmar 52 patrones, SHA exacto, alteración rechazada, solo 300/500/800, ausencia de tiempos y claves. Añadir datos sintéticos pequeños para fallos, sin modificar archivos distribuidos.
- [ ] Ejecutar `python -m pytest tests/planner/test_catalog.py tests/api/test_schemas.py -q`: deben fallar por módulo/funcionalidad ausente, no por error de fixture.
- [ ] Implementar tipos/interfaces, loader de bytes/hash y geometría/identidad/procedencia, esquemas estrictos y settings. Config: `ORS_API_KEY`, `API_ALLOWED_ORIGINS`, `CATALOG_DIRECTORY`; no fallback a datos incompletos. Registrar extra `api` con FastAPI/HTTPX/Uvicorn fijados; setuptools incluye `rutas_duitama*` además de `tools*`. CI instala `.[api,dev]` en 3.10/3.13.
- [ ] Ejecutar tests focalizados y `python -m pytest -q`; loader debe leer los 52 derivados del repo. Verificar instalación de herramientas sin extra API. Registrar versiones exactas y compatibilidad.
- [ ] Commit `feat: define planner catalog and contract`; revisar antes de entregar tipos/fixtures a frontend.

### Task 2: posiciones dirigidas, candidatos y recorte

**Files:** crear `rutas_duitama/geometry.py`, `tests/planner/test_geometry.py`.

**Interfaces:** `distance_m(a: Point,b: Point)->float`; `CandidatePositions(positions: tuple[Position,...],limited: bool)`; `candidate_positions(pattern: Pattern,point: Point,radius_m: int)->CandidatePositions`; `clip_pattern(pattern: Pattern,start: Position,end: Position)->tuple[Point,...]`. Distancias haversine y proyección en plano local centrado en el segmento; comprobación geodésica del radio y tolerancias, sin dependencia GIS nueva.

- [ ] Escribir `test_same_coordinate_distinct_occurrences`, `test_clip_interpolates_both_ends`, `test_reverse_and_zero_length_rejected`, `test_candidate_limit_sets_truncation`, `test_repeated_vertex_not_a_new_connection`: comprobar índices distintos, extremos fraccionales exactos, conservación de vértices, seis posiciones con limited=True cuando hay más y sin cierre artificial.
- [ ] Ejecutar `python -m pytest tests/planner/test_geometry.py -q`, comprobar RED.
- [ ] Implementar funciones con longitudes acumuladas estables, deduplicación solo de misma ocurrencia/posición, extremos válidos y rechazo de valores no finitos. Mantener segmentos de longitud cero sin divisiones por cero y sin inventar distancias.
- [ ] Ejecutar tests focalizados y recortes de cada patrón real, comparando extremos y orden con el GeoJSON auditado; PASS.
- [ ] Commit `feat: add directed pattern geometry`; revisión independiente.

### Task 3: búsqueda directa y presupuesto

**Files:** crear `rutas_duitama/planner.py`, `tests/planner/test_planner.py`, `tests/planner/fakes.py`.

**Interfaces:** `DirectPlanner(catalog: CatalogSnapshot,walking: WalkingProvider,rules: tuple[StopRule,...]=())`; `await planner.plan(query: DirectQuery)->PlanResult`. Configuración de límites con máximos de Global Constraints; reloj y proveedor inyectables para tests sin esperas reales.

- [ ] Escribir `test_boarding_precedes_alighting`, `test_flexible_point_not_distant_stop`, `test_both_walks_respect_limit`, `test_max_12_pairs_24_calls_4_concurrent`, `test_truncated_empty_is_not_no_transport`, `test_partial_provider_failure`, `test_deadline_returns_verified_results_or_timeout`, `test_prohibited_interval_excludes_endpoint`, `test_deterministic_three_distinct_senses`. Afirmar bus >=25 m, 24 llamadas máximo, una por sentido, tres máximo y flags correctos.
- [ ] Ejecutar `python -m pytest tests/planner/test_planner.py -q`, comprobar RED.
- [ ] Implementar generación dirigida, shortlist estable, consultas cancelables, gap máximo 15 m, distancias, recorte y dominancia. Camino inexistente/por distancia descarta par; fallo técnico marca incompleto. Sin resultados y fallo técnico lanza ProviderError; deadline sin resultados lanza timeout. Fuera del sobre ampliado 800 m y puntos <25 m retornan sus outcomes antes de gastar llamadas. Catálogo actual no aporta reglas verificadas: colección vacía explícita.
- [ ] Ejecutar tests focalizados, incluyendo misma calle repetida y calendario de cancelación; comparar recorte de bus con Task 2, no con una ruta vial calculada.
- [ ] Commit `feat: plan direct historical journeys`; revisión independiente.

### Task 4: adaptadores reales de lugares y caminatas

**Files:** crear `rutas_duitama/providers/{ors,cache}.py`, `tests/planner/test_ors.py`, `tests/planner/test_cache.py`, fixtures HTTP en `tests/planner/fixtures/ors/`.

**Interfaces:** `OrsWalkingProvider(client: httpx.AsyncClient,key: str|None)` y `OrsPlacesProvider(client,key)` implementan Protocols de Task 1. `TTLCache(max_entries=256,ttl_seconds=300,clock=monotonic)`; keys direccionales, sin redondear posiciones de ocurrencias del bus.

- [ ] Escribir `test_foot_walking_direction_and_headers`, `test_search_bounded_results`, `test_inverted_or_far_endpoints_rejected`, `test_nonfinite_distance_rejected`, `test_429_timeout_and_malformed`, `test_no_path_is_not_provider_outage`, `test_cache_expires_and_evicts`, `test_logs_contain_no_coordinates_or_key`. MockTransport, sin llamadas reales. Comprobar ambos extremos contra los puntos solicitados, tolerancia 15 m; ningún tramo con distancia incoherente menor que su cota geodésica salvo tolerancia numérica 1 m.
- [ ] Ejecutar `python -m pytest tests/planner/test_ors.py tests/planner/test_cache.py -q`, comprobar RED.
- [ ] Verificar documentación oficial vigente de ORS antes de fijar URLs/parámetros y codes de no_path; usar `/v2/directions/foot-walking/geojson` y geocoding search documentado, search reutilizado para sugerencias, sin endpoint autocomplete dedicado. Timeouts por solicitud 8 s, cero reintentos automáticos de caminata para mantener presupuesto. Clave en header donde se admite, sin debug HTTP ni URLs secretas en errores. Validar hasta cinco lugares finitos cerca de cobertura. Caché solo éxitos, acotada y direccional; falta de clave retorna unconfigured.
- [ ] Ejecutar tests con 429, JSON inválido, extremos invertidos y caché concurrente; asegurar que error no queda cacheado ni crea una línea recta.
- [ ] Commit `feat: add places and walking providers`; revisión independiente.

### Task 5: API ensamblada y contrato exportado

**Files:** crear `rutas_duitama/api/app.py`, `tests/api/{test_app,test_privacy}.py`, `docs/contracts/direct-planner-v1/openapi.json`; modificar README, `.env.example` y CI si se necesitan checks de contrato.

**Interfaces:** `create_app(settings: Settings|None=None,*,catalog_loader=load_catalog,walking=None,places=None)->FastAPI`. Lifespan valida catálogo y prepara clientes. Uvicorn factory: `uvicorn rutas_duitama.api.app:create_app --factory` usando Settings.from_env() cuando no se suministran settings. Endpoints y serialización exactos de Task 1.

- [ ] Escribir `test_health_without_key`, `test_direct_response_three_legs_and_provenance`, `test_schema_and_catalog_version_match`, `test_invalid_body_does_not_echo_input`, `test_failure_outcomes_and_status_codes`, `test_cors_allowlist`, `test_startup_rejects_corrupt_catalog`, `test_queries_not_in_access_logs`. Afirmar 503 sin proveedores, 422 sin detalles sensibles, 504 sin resultado y 200 incompleto con resultados comprobados.
- [ ] Ejecutar `python -m pytest tests/api -q`, comprobar RED.
- [ ] Implementar app, lifespan, deadline, serialización, handler de validación sanitizado y CORS. Settings tiene defaults seguros para desarrollo local; no CORS comodín. Logging de salud/codes/duración sin ubicaciones y sin querystrings upstream. La API sigue disponible sin clave, health marca proveedores false y viajes/search devuelven 503.
- [ ] Ejecutar tests API y suite backend completa en 3.10/3.13; exportar OpenAPI y ejemplos sin key. Añadir comprobación CI de contrato no desactualizado. README documenta `pip install -e '.[api,dev]'` y arranque, incluidos servicios no configurados.
- [ ] Commit `feat: expose direct planner API`; revisión del contrato antes de integrar frontend.

### Task 6: cliente, formulario y estado de planificación

**Files:** crear `src/planner/{types,client,state,usePlanner}.ts`, `src/planner/{PlaceInput,JourneyForm,JourneyResults}.tsx`, `src/planner/Planner.module.css`, tests colocados junto a cada unidad; modificar `src/App.tsx`, `.env.example`; copiar spec, plan, OpenAPI y ejemplos exactos a `docs/` frontend.

**Interfaces:** `searchPlaces(query:string,signal:AbortSignal):Promise<PlacesResult>`; `planDirect(query:DirectQuery,signal:AbortSignal):Promise<PlanResult>`; `usePlanner()` expone estado, elegir/editar origen o destino, obtener sugerencias y confirmar lugar, intercambiar, cambiar límite, buscar viaje y seleccionar alternativa. `PlannerState` es union idle/loading/error/ready y mantiene identidades de solicitudes; puntos elegidos separados del texto.

- [ ] Escribir `client.test.ts` para contrato válido, [lon,lat] invertido, distancia/flag no finito, hash distinto del catálogo local y error sanitizado. Escribir `state.test.ts` y `usePlanner.test.tsx` para editar invalida, intercambio retira resultados, A→B→A y cancelación de texto/viaje. Fixtures vienen de contrato backend; no mock del hook en integración.
- [ ] Ejecutar Vitest focalizado, comprobar RED. Copiar contrato antes de implementar parser para evitar acordar dos formas distintas.
- [ ] Implementar cliente con `VITE_API_BASE_URL` como URL absoluta configurable del prefijo backend (desarrollo `http://127.0.0.1:8000/`); resolver `api/v1/...` relativo a ese prefijo, sin depender de la base Vite. Validar respuesta en runtime, AbortSignal y sin secretos. Un viaje con catálogo distinto no se dibuja; mensaje de versión incompatible. Formularios con labels, Enter/botón Buscar, confirmar lugar, 300/500/800 inicial 500, intercambio y solicitud voluntaria de ubicación. Navegación «Planear viaje»/«Explorar rutas» dentro de App sin nuevo router.
- [ ] Ejecutar tests focalizados y pruebas App existentes; types/lint PASS. API caída deja explorador funcionando. Separar búsquedas por extremo: cancelar solo la respuesta afectada, conservando el punto confirmado del otro extremo.
- [ ] Commit `feat: add origin destination journey form`; revisión independiente.

### Task 7: itinerarios, selección en mapa y navegador

**Files:** crear `src/map/PlannerLayers.tsx`, `src/planner/JourneyResults.test.tsx`, `e2e/planner.spec.ts`; modificar `src/map/RouteMap.tsx`, `MapEffects.tsx`, `components/RouteViewport.tsx`, App/CSS y Playwright config para API de pruebas controlada. No reemplazar fixtures o los 14 escenarios históricos.

**Interfaces:** mapa recibe `plannerOverlay: {origin:Point|null,destination:Point|null,alternative:JourneyAlternative|null,picking:'origin'|'destination'|null}` y `onPick(point:Point)`. Las capas son declarativas y se retiran cuando alternative=null; al explorar se presenta únicamente la geometría histórica elegida.

- [ ] Escribir E2E `text_confirmation_to_three_legs`, `map_pick_and_interchange`, `geolocation_denied`, `stale_response_no_layers`, `api_failure_explorer_still_works`, `unknown_access_gaps_not_drawn_as_walk`, `keyboard_journey_and_catalog`. Afirmar una MapContainer estable al cambiar modos, tres tramos con estilos/etiquetas, cero líneas de itinerario tras editar, incertidumbre visible y ningún tiempo inventado.
- [ ] Ejecutar nuevos casos en 390×844 y 1280×800 con respuestas HTTP controladas y teselas fixture; deben fallar por UI ausente. Bloquear toda red externa como suite existente.
- [ ] Implementar selección/pins accesibles, capas walk discontinuas/bus continuo, fit de alternativa y tarjetas textuales con distancias, operador nullable, aviso histórico/acceso/detención y avisos búsqueda limitada/incompleta. No conectar gap como segmento transitable. Mantener avisos de teselas y atribución existentes.
- [ ] Ejecutar todos los tests frontend, verify:data, typecheck, lint, build y Playwright; revisar capturas móvil/escritorio. Dist y previews del usuario se conservan; E2E usa dist-e2e y puerto de pruebas propio.
- [ ] Commit `feat: show direct journeys on persistent map`; revisión independiente.

### Task 8: comprobación integrada, configuración y PR

**Files:** crear `tests/api/test_contract_examples.py`, `src/planner/contract.test.ts`, `docs/data/direct-planner-verification.md` en ambos repositorios; actualizar README de ambos con resultados y límites.

- [ ] Crear prueba de ejemplos contra OpenAPI/backend y parser/frontend; probar mismo recorrido real recortado, catálogo exacto y estados de servicio. Incluir un caso real de repetición de geometría si el catálogo lo aporta; nunca inventar un caso histórico, usar sintético para lo ausente.
- [ ] Ejecutar contratos y verificaciones de ambas ramas; ejecutar smoke local frontend→API con proveedores inyectados exclusivamente en test, sin habilitar mocks de producto.
- [ ] Buscar credencial existente únicamente en configuración autorizada sin mostrar su valor. Si no existe, preparar integración y solicitar al usuario configurar `ORS_API_KEY`; no crear cuentas o activar pagos. Documentar la acción exacta necesaria; este paso no impide completar el código y pruebas offline.
- [ ] Con clave configurada, ejecutar búsqueda y caminatas reales de una consulta conocida de Duitama usando proveedor actual. No guardar las ubicaciones personales del usuario ni la key. Registrar fecha, versión, resultado y fallos sin afirmar servicio vigente. Sin clave o cobertura, informe dice explícitamente «integración real pendiente», nunca «funcional en modo real».
- [ ] Revisión independiente final de ambas ramas y contrato, corregir hallazgos importantes y repetir solo checks afectados. Publicar ramas y PR con resultados reales, limitaciones y dependencia de configuración; adjuntar ambos PR a este chat, comprobar CI. No merge/deploy automático.
- [ ] Entregar enlaces y preview del incremento. Validación operativa actual permanece última; transbordos es otro incremento, no añadido a estos PR.

## Autorrevisión del plan

Cobertura: interfaz/selección (6–7), catálogo/procedencia (1), dirección/ocurrencias (2–3), caminatas/lugares (4), API/privacidad (5), cuotas/errores (3–5), compatibilidad y proveedor real (8). Los cinco riesgos de Review Focus tienen tests nombrados. Valores exactos se mantienen en Global Constraints. No implementación ni alta de dependencias durante preparación de este documento.

El método de agentes está preservado de la conversación. Una vez el usuario revise este plan, iniciar `subagent-driven-development`; el contrato precede a trabajos paralelos y cada tarea tiene revisión independiente. No volver a pedir autorización para pasos rutinarios ya incluidos.

Actualización UX aprobada 2026-10-05: tarjetas compactas con ruta/operador/sentido y tres distancias, detalles nativos de coordenadas y acceso. Aviso histórico compartido una sola vez. GPS/mapa conservan sus coordenadas; /places/reverse ofrece solo etiqueta aproximada de dirección/calle a no más de 100 m (distancia geométrica independiente). Fallo o ausencia de etiqueta conserva Mi ubicación/Punto seleccionado. Edición, intercambio y desmontaje cancelan respuestas antiguas.
