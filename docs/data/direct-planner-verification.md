# Verificación del planificador directo — 2026-10-04

Se comprobó el incremento local con Python 3.13 y Node 24.21.0. La comprobación de Python 3.10 y la publicación/CI de ambas ramas corresponden al controlador y siguen pendientes. No hay merge ni despliegue.

## Contrato y datos

El catálogo conserva 26 rutas, 52 sentidos y SHA256 `25b86d8364f25f4867ba35e9ac917b7150cf23212d546025e9427da8f0729c68`. Ninguna geometría histórica se regeneró. `examples.json` conserva A1-1 como ejemplo de estructura: sus hashes pertenecen al catálogo, sus coordenadas son ilustrativas. `historical-examples.json` añade un recorte auditado A3-1 y la repetición real B2-1 entre vértices 68 y 100. Sus caminatas de cero metros son fixtures exclusivas de pruebas, no evidencia del proveedor.

Python valida y serializa los ejemplos con los modelos estrictos y compara el OpenAPI servido con el snapshot guardado. TypeScript ejecuta el parser real sobre los mismos ejemplos y todos los estados. El cliente rechaza propiedades adicionales en cada objeto, geometrías invertidas, hashes incompatibles y snapping mayor de 15 m. El test backend compara los recortes con los vértices y hashes del catálogo real y verifica ambas ocurrencias de B2-1 sin colapsarlas.

## Checks offline

- Backend: `python -m pytest -q`: **367 passed, 4 skipped**, una advertencia de deprecación de Starlette TestClient/httpx. Las omisiones corresponden a datos históricos externos ausentes y permisos de symlink del sistema/cuenta; se conservan explícitas.
- Frontend: `node node_modules/vitest/vitest.mjs run --configLoader native`: **157 passed**, 12 archivos.
- `npm run lint`, `npm run build`: correctos. Build incluye verificación de los 52 archivos y `tsc -b`.
- `node node_modules/@playwright/test/cli.js test`: **28 passed**, escritorio y móvil, con red externa bloqueada y fixtures exclusivas de pruebas; salida en `dist-e2e/`.
- Cada proceso de comprobación retiró `NO_COLOR` de su propio entorno para evitar conflicto con `FORCE_COLOR`; no se modificó configuración global.

La advertencia TestClient indica una futura migración del adaptador de pruebas a httpx2. Se conserva visible; requiere evaluar compatibilidad FastAPI/Starlette/httpx en un cambio separado. No se actualizó una dependencia mayor ni se suprimió la advertencia. Python 3.10 aún necesita la ejecución efectiva de CI.

## Smoke HTTP con proveedores exclusivamente de prueba

Desde backend, con `PYTHONPATH` en la raíz, ejecutar `python -m uvicorn tests.api.fixture_server:app --host 127.0.0.1 --port 8001 --no-access-log`. En frontend, compilar y arrancar `npm run preview -- --host 127.0.0.1 --port 4178 --strictPort`; ejecutar `node scripts/planner-network-smoke.mjs --injected`.

El script usa Chromium, el producto compilado y el hook/cliente reales. Solo en este modo redirige la URL API local hacia el servidor HTTP de pruebas y sustituye las teselas por una fixture. El servidor inyecta proveedores exclusivamente desde `tests/api/fixture_server.py`. Resultado: health/search/direct **200**, **ready**, dos alternativas y tres capas del viaje. No existe modo mock ni fallback en el producto.

## Integración real comprobada

La clave ORS existente se cargó únicamente desde el `.env` backend ignorado, sin registrar su valor ni encabezados, consultas o coordenadas. No se crearon cuentas, servicios pagos ni secretos de GitHub. Para otra instalación: configurar `ORS_API_KEY` en backend y `API_ALLOWED_ORIGINS` con el origen local explícito; reiniciar Uvicorn. `VITE_API_BASE_URL` es pública y apunta a la API, nunca a una credencial.

Una única aceptación acotada usó la app real con su lifespan, pool de cuatro conexiones, adaptadores/cache reales y frontera ASGI en proceso aislado. Referencias públicas del recorrido A3-1, límite 300 m por extremo, deadline 30 s, sin reintentos. Health **200**, búsqueda **200** con cinco lugares, direct **200/ready**, tres alternativas, **634,9 ms**, `search_limited=true`, `provider_incomplete=false`. Tres respuestas reales del proveedor **200**: una búsqueda y dos cargas peatonales coalescidas por cache; duraciones 725,1 / 212,9 / 568,5 ms. Ningún error HTTP. Este proceso aislado no permite reconstruir el timeout previo del servidor.

Después, `node scripts/planner-network-smoke.mjs` comprobó Chromium→preview 4178→API real existente 8000 sin intercepción de respuestas ni teselas. El buscador real del hook mostró cinco lugares; se eligieron dos referencias públicas A3-1 mediante el formulario y el intercambio de extremos. Se simuló solamente la entrada de geolocalización con esas referencias públicas, no una ubicación personal ni una respuesta del proveedor. Health/search/direct **200**, **ready**, tres alternativas y tres capas. Esta es evidencia puntual del 2026-10-04, no garantía de disponibilidad futura o vigencia del transporte.

La causa anterior de 503 fue la respuesta ORS singleton de distancia cero, corregida y revisada antes de esta tarea. El 504 posterior anterior conserva causa exacta desconocida; no se reprodujo en estas dos aceptaciones. No se atribuye a una caída del proveedor, cuota o defecto sin evidencia.

## Límites

Operación actual, detención y acceso permanecen `unverified`; el abordaje/descenso sugerido no son paradas oficiales. La búsqueda limitada se comunica y no se afirma ausencia de transporte. Sin transbordos, horarios, tiempos, tarifas ni garantías de seguridad. El explorador histórico continúa funcionando sin API; catálogo incompatible impide dibujar itinerarios. Validación operativa actual permanece como paso final separado.
