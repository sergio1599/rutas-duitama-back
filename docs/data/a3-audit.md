# Auditoría reproducible de A3

El piloto obtiene candidatos geométricos de ambos sentidos de 2016. Su uso como servicio confirmado en planificación sigue bloqueado: la operación actual permanece `unverified`.

## Instalación y ejecución

Requiere Python 3.10 o posterior. La ejecución usa solamente la biblioteca estándar y no accede a la red. Desde el backend, en PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pytest -q
```

La copia de referencia debe estar en una carpeta hermana y fijada al commit documentado. Obtenerla requiere red una sola vez:

```powershell
git clone https://github.com/jhergon/jhergon.github.io ../referencia-duitamap
git -C ../referencia-duitamap checkout --detach 3c09710127d387425898de578a0a91134b2f221e
```

La CLI lee únicamente `A3-1.geojson` y `A3-2.geojson`; los otros archivos quedan fuera de este piloto:

```powershell
# Sin evidencia: needs_review, sin geometría.
.\.venv\Scripts\python.exe -m tools.a3_audit --source ../referencia-duitamap/data --output data/derived/a3/no-evidence
# Evidencia explícita para los hashes históricos: candidate.
.\.venv\Scripts\python.exe -m tools.a3_audit --source ../referencia-duitamap/data --output data/derived/a3 --evidence data/evidence/a3-order.json
```

En Linux/macOS usar `.venv/bin/python`. Los comandos de auditoría funcionan sin red y nunca descargan evidencia implícitamente. Un origen distinto no hereda el commit del manifiesto: el informe identifica nombre, SHA256, extracción y declaración de licencia reales del archivo leído.

## Salidas y errores

Se escriben `report.json`, `report.md`, `A3-1-candidate.geojson` y `A3-2-candidate.geojson`. Los informes contienen inventario de puntos con etiquetas, relaciones originales, componentes, extremos, ramificaciones, duplicados, observaciones y errores de normalización. La generación lleva fecha UTC y los nombres de fuente no incluyen rutas absolutas locales. La fecha del origen es de extracción, no de vigencia.

Los GeoJSON incluyen licencia, hash, fecha del origen, referencia de evidencia, etiqueta histórica y validez operacional sin verificar. Con `needs_review`, la colección queda vacía. Una nueva ejecución sin evidencia reemplaza candidatos previos con colecciones vacías para evitar geometría obsoleta.

La salida debe estar fuera de la carpeta del origen y no colisionar con fuentes o evidencia. Ambos GeoJSON y toda la evidencia se validan antes de crear o sobrescribir informes. Un archivo malformado devuelve código 1 y stderr con archivo/contexto, sin cambiar resultados previos. Los archivos se preparan y se reemplazan atómicamente uno a uno; una interrupción del sistema durante esos reemplazos no es una transacción de los cuatro archivos. El código 0 significa auditoría producida, incluso con `needs_review`.

## Contrato de evidencia

`data/evidence/a3-order.json` usa `schema_version: 1` y `routes` con exactamente `A3-1` y `A3-2`. Cada sentido requiere `source_ref`, `source_sha256` y `occurrences`, una lista de objetos `{ "source_id": "way/…", "reverse": false }`. Los IDs son enteros o cadenas no vacías; `reverse` es booleano JSON; SHA256 es hexadecimal minúscula de 64 caracteres. No hay coerción de tipos: duplicados JSON, valores no finitos y estructuras inválidas fallan explícitamente.

Los objetos opcionales `metadata` y `provenance` conservan procedencia. Los metadatos globales se exportan en `routes.<sentido>.evidence.metadata` del informe y en la evidencia de cada GeoJSON; `evidence.provenance` conserva por separado la procedencia de cada sentido. El `order_sha256` opcional se verifica como SHA256 del UTF-8 de las ocurrencias serializadas con `sort_keys=True`, `separators=(",", ":")` y `ensure_ascii=False`. Liga IDs y orientación, incluidos repetidos. La evidencia incluida identifica versión, URL histórica estable, fecha de consulta y método de orientación.

La normalización exige hash coincidente, cobertura completa, IDs conocidos y no ambiguos, respeto de `oneway` conocido y continuidad exacta de extremos. No inventa enlaces ni ajusta coordenadas ni toma el orden de features como orden de viaje. Fallos semánticos como hash distinto quedan en `needs_review` sin geometría. Una excepción de circulación de bus requiere evidencia propia: el contrato actual no la modela y conserva el conflicto para revisión.

## Resultados reales del 3 de octubre de 2026

La fuente [jhergon/jhergon.github.io](https://github.com/jhergon/jhergon.github.io/tree/3c09710127d387425898de578a0a91134b2f221e/data) se fijó al commit `3c09710127d387425898de578a0a91134b2f221e`. Ambos archivos declaran extracción `2016-10-01T18:56:02Z` y datos OSM bajo ODbL. El [manifiesto](../../data/manifests/a3.json) conserva declaraciones y hashes completos.

| Sentido | Segmentos / ocurrencias | Coordenadas ordenadas | Componentes / extremos / ramificaciones | Versión histórica | Con / sin evidencia |
| --- | --- | --- | --- | --- | --- |
| A3-1 | 36 / 36 | 108 | 1 / 2 / 0 | 6537685 v19 | candidate / needs_review |
| A3-2 | 33 / 33 | 102 | 1 / 2 / 0 | 6537708 v13 | candidate / needs_review |

Ambos tienen cero IDs y geometrías duplicados, cero huecos y cero conflictos de `oneway` en la secuencia comprobada. Persisten `coordinate_topology_provisional`, `layer_bridge_review_required` y `missing_osm_node_ids`: hay etiquetas relacionadas con desniveles que necesitan revisión física. A3-1 conserva 10 puntos y A3-2 conserva 8. Los [informes con evidencia](../../data/derived/a3/report.md) y [sin evidencia](../../data/derived/a3/no-evidence/report.md) conservan detalles y puntos sin inferir paraderos. Los bytes originales se preservaron en ambas ejecuciones.

Se recuperaron [6537685/19](https://api.openstreetmap.org/api/0.6/relation/6537685/19.json), fechada `2016-09-24T21:48:17Z`, y [6537708/13](https://api.openstreetmap.org/api/0.6/relation/6537708/13.json), fechada `2016-09-20T15:04:23Z`. Sus miembros de vía coinciden completamente con los segmentos originales. La orientación conserva la secuencia histórica y usa la única solución continua de extremos exactos; `normalize()` la volvió a verificar antes de exportar.

La [comparación separada](../../data/derived/a3/current-comparison.json) conserva instantáneas consultadas el 3 de octubre de 2026: 6537685 v32, fechada `2026-05-18T18:21:54Z`, con 42 miembros; y 6537708 v24, fechada `2023-07-21T17:20:55Z`, con 37. Cambiaron membresía y etiqueta a `TUNDAMA-3`. Sus tags de tarifa, intervalo y horario permanecen sin verificar y no son orientación para pasajeros. No se mezclan las vías actuales con geometría de 2016.

## Qué falta para aprobar cada sentido

Para A3-1 y A3-2 falta contrastar recorridos actuales, sentido de circulación, restricciones de acceso/detención y operación con observación o evidencia actual fiable. Faltan nodos OSM para verificar conectividad física y cualquier excepción de circulación aplicable. Los candidatos no prueban tiempos, tarifas, horarios, frecuencia, seguridad de abordaje ni paradas oficiales. Si se confirman recorridos diferentes, necesitan fuentes nuevas y evidencia ligada a sus hashes.

## Atribución y decisiones

Los derivados conservan la declaración de los GeoJSON: datos de [OpenStreetMap y sus contribuidores](https://www.openstreetmap.org/copyright) bajo [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Esa atribución corresponde a datos y no asigna automáticamente licencia al código. La fuente externa se conserva sin modificaciones.

Se trabajó en un checkout hermano para preservar la rama principal y la ruta relativa del origen. Se eligió evidencia completa ligada al hash. Las pruebas históricas son opcionales y se omiten si falta el checkout externo; las sintéticas funcionan en limpio. La extracción de tareas con PowerShell fue una decisión de proceso sin efecto en producto. CI se limita a instalar y ejecutar pytest en Python 3.10/3.13; su ejecución remota debe verificarse después de publicar la rama.
