# Rutas Duitama — Backend

El código original de este repositorio se distribuye bajo la [licencia MIT](LICENSE). Los datos históricos derivados de OpenStreetMap mantienen su atribución y su [licencia ODbL](https://www.openstreetmap.org/copyright).

Herramienta local para auditar los datos históricos de rutas en Duitama, Boyacá. Lee GeoJSON, informa conectividad y anomalías y reconstruye geometría únicamente con evidencia explícita de orden ligada a los bytes del origen.

El catálogo completo incluye 26 rutas y 52 sentidos geométricos históricos de 2016, respaldados por snapshots de OpenStreetMap y auditoría offline. Se recuperaron 45 automáticamente y siete mediante revisión documentada de identidad por etiquetas `ref` ausentes. Su operación actual sigue sin verificar. Ver [informe de recuperación](docs/data/historical-recovery-2026-10-04.md). La API permite buscar viajes directos mediante caminatas verificadas por el proveedor configurado; está desplegada en AWS Lambda detrás de API Gateway. Consulta la [configuración de despliegue](infra/aws-lambda-deployment.md).

Requiere Python 3.10 o posterior; la ejecución usa solamente la biblioteca estándar. Desde este repositorio, en PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tools.a3_audit --source ../referencia-duitamap/data --output data/derived/a3/no-evidence
.\.venv\Scripts\python.exe -m tools.a3_audit --source ../referencia-duitamap/data --output data/derived/a3 --evidence data/evidence/a3-order.json
# Catálogo reproducible: preparar snapshot canónico según docs/data/historical-catalog.md
.\.venv\Scripts\python.exe -m tools.route_catalog audit --source .superpowers/sdd/2026-10-04-catalogo-historico/canonical-lf-source/data --output data/derived/catalog --evidence data/evidence/catalog-order.json --source-commit 3c09710127d387425898de578a0a91134b2f221e
# Comando explícito de red para cuando haya acceso a OSM:
.\.venv\Scripts\python.exe -m tools.route_catalog collect-evidence --source .superpowers/sdd/2026-10-04-catalogo-historico/canonical-lf-source/data --output data/evidence/catalog
```

En Linux/macOS, sustituir `.\.venv\Scripts\python.exe` por `.venv/bin/python`. CI instala el paquete y ejecuta pytest en Python 3.10 y 3.13. Las pruebas sintéticas funcionan sin datos externos; las históricas se omiten explícitamente cuando falta la copia hermana.

La fuente se conserva en `../referencia-duitamap`, desde [jhergon/jhergon.github.io](https://github.com/jhergon/jhergon.github.io), commit `3c09710127d387425898de578a0a91134b2f221e`. No se incluye aquí ni se modifica. Los GeoJSON declaran datos OpenStreetMap bajo ODbL. El [manifiesto](data/manifests/a3.json) conserva commit, hashes y atribución; esa declaración no determina la licencia del código.

Consultar [catálogo, comandos y límites](docs/data/historical-catalog.md), [auditoría A3](docs/data/a3-audit.md), [arquitectura](docs/architecture/2026-10-03-rutas-duitama-design.md) y [plan del piloto](docs/plans/2026-10-03-piloto-a3.md). El [frontend](https://github.com/sergio1599/rutas-duitama-front) usa React + Vite.

El abordaje y descenso serán flexibles a lo largo del recorrido; los puntos sugeridos no serán paradas oficiales ni garantizarán detención exacta. Los puntos históricos, incluidos semáforos, conservan sus etiquetas y no se importan automáticamente como paraderos. No se afirman vigencia, tarifas, horarios ni tiempo total sin evidencia actual.

Los cambios se trabajan en ramas y pull requests con alcance y comprobaciones. El contrato HTTP versionado se conserva en `docs/contracts/direct-planner-v1/openapi.json` y CI comprueba que coincide con la API. Credenciales y variables locales quedan fuera del repositorio.


Para la API opcional, instalar desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[api,dev]'
.\.venv\Scripts\python.exe -m uvicorn rutas_duitama.api.app:create_app --factory --host 127.0.0.1 --port 8000 --env-file .env --no-access-log
```

Preparar `.env` local a partir de `.env.example`; este archivo está ignorado por Git. Uvicorn carga el archivo al arrancar; `Settings.from_env()` solo lee variables del proceso. `ORS_API_KEY` configura ORS/HeiGIT en el backend. `API_ALLOWED_ORIGINS` acepta una lista explícita separada por comas (sin comodín); el valor predeterminado es vacío. `CATALOG_DIRECTORY` apunta al catálogo histórico validado. El cliente HTTP no reintenta ni sigue redirecciones y se cierra al detener la API.

`POST /api/v1/journeys/options` y `POST /api/v1/journeys/direct` reciben `{origin:{lat,lon},destination:{lat,lon},max_walk_m:500}`. La consulta combinada devuelve primero hasta seis alternativas directas, una por código de ruta, y después hasta tres alternativas con un transbordo. Cada grupo se ordena por distancia total a pie y luego por distancia en bus. El proveedor peatonal verifica las caminatas de acceso, enlace y salida. El límite elegido rige por separado para acceso y salida, y el enlace tiene un límite de 300 m. El índice histórico usa puntos con un espaciado máximo de 40 m y la búsqueda verifica hasta cuatro candidatos con transbordo. El campo `search_limited` indica este alcance. Los puntos sugeridos conservan sus estados operativos, de detención y de acceso sin verificar. [Ejemplos del contrato combinado](docs/contracts/direct-planner-v1/options-examples.json).

`GET /api/v1/health` muestra el estado del catálogo y de los proveedores. `POST /api/v1/places/search` recibe `{query}` y `POST /api/v1/places/reverse` recibe `{point:{lat,lon}}`. Un catálogo corrupto impide arrancar. Una entrada inválida devuelve 422. Las consultas que dependen de proveedores devuelven 503 si falta la clave. La consulta combinada comparte un plazo de 30 segundos y hasta cuatro llamadas peatonales simultáneas. Si vence el plazo, devuelve 200 con las alternativas verificadas y sus indicadores de búsqueda incompleta, o 504 cuando no logró verificar ninguna.

Las pruebas funcionan sin red: `python -m pytest -q`. El test `test_schema_and_catalog_version_match` verifica el snapshot OpenAPI en la matriz CI Python 3.10/3.13. El servidor escucha solamente en loopback con el comando anterior y registra estados/duración sin puntos, consultas ni cuerpos.

Verificación integrada del 2026-10-04: 367 pruebas backend pasan (4 omisiones explícitas), contrato histórico compartido y aceptación ORS real con tres alternativas. El navegador conectado a la API local también obtuvo tres alternativas. Son comprobaciones puntuales y todos los estados operativos siguen sin verificar. Consultar [evidencia, configuración y límites](docs/data/direct-planner-verification.md); Python 3.10/CI y publicación de PR pendientes de comprobación del controlador.

## Arranque local de la API (Windows/PowerShell)

Requisitos: Python 3.12 o posterior (necesario para `local-walking`/Valhalla) y una clave de [openrouteservice](https://openrouteservice.org/) para buscar lugares por texto.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[api,local-walking]'
Copy-Item .env.example .env
```

Edita `.env` (ignorado por Git, guarda como UTF-8):

| Variable | Valor para desarrollo local |
| --- | --- |
| `ORS_API_KEY` | Tu clave de openrouteservice. Sin ella `/api/v1/places/search` y `/places/reverse` devuelven 503 (`provider_unavailable`) y el buscador del frontend no funciona. |
| `API_ALLOWED_ORIGINS` | `http://localhost:5173` (origen del frontend; sin comodines). Si usas otro puerto o `127.0.0.1`, agrégalo separado por comas. |
| `CATALOG_DIRECTORY` | `data/derived/catalog` |
| `VALHALLA_CONFIG` | `data/walking/valhalla.json` para calcular caminatas con la red local incluida; vacío usa openrouteservice. |

```powershell
.\.venv\Scripts\python.exe -m uvicorn rutas_duitama.api.app:create_app --factory --host 127.0.0.1 --port 8000 --env-file .env --no-access-log
```

Verifica con `curl http://127.0.0.1:8000/api/v1/health`: debe responder `"status":"ready"` y `"providers":{"places":true,"walking":true}`. `places:false` indica que falta `ORS_API_KEY`. Los avisos de Valhalla sobre `tile extract` o `traffic.tar` son normales y no impiden el arranque. Después levanta el [frontend](https://github.com/sergio1599/rutas-duitama-front) con `VITE_API_BASE_URL=http://127.0.0.1:8000/`.

## Caminatas con Valhalla local

Con Python 3.12 o superior, instala el backend con
`python -m pip install -e ".[api,local-walking]"`. Construye la red con un
extracto OSM PBF de Duitama y sus alrededores (rectángulo de prueba
`-73.075,5.780,-72.981,5.864` en orden oeste, sur, este, norte). Conserva
los nodos de las vías completas y las restricciones de acceso.

```sh
valhalla_build_config --mjolnir-tile-dir /ruta/absoluta/duitama-tiles --mjolnir-id-table-size 15000000000 > valhalla.json
valhalla_build_tiles -c valhalla.json duitama.osm.pbf
```

Configura `VALHALLA_CONFIG` con la ruta de `valhalla.json` y arranca el
backend normalmente. El proceso carga esa red para calcular las caminatas.
`ORS_API_KEY` sigue habilitando las búsquedas de lugares. Sin
`VALHALLA_CONFIG`, el backend calcula las caminatas con openrouteservice.

Datos del grafo: © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL.
