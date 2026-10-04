# Catálogo histórico completo

La fuente fija es `jhergon/jhergon.github.io` en el commit `3c09710127d387425898de578a0a91134b2f221e`: 26 rutas, 52 sentidos. El catálogo conserva todos los nombres válidos de archivo, con orden natural, aunque un sentido esté malformado. Los originales no se modifican. Los extremos y el operador provienen únicamente de etiquetas inequívocas de la relación de bus; información ausente queda `null`. Identidad discrepante o metadatos ambiguos requieren revisión.

La auditoría funciona sin red y acepta un subconjunto de evidencia schema 1 con el mismo contrato A3 de `source_ref`, `source_sha256`, `occurrences` y `provenance`. Un registro inválido afecta ese sentido; un documento JSON inválido bloquea toda la evidencia de ese documento. Un original ilegible queda pendiente con `source_unreadable` y SHA256 `null`; un original legible malformado, incluso JSON excesivamente anidado, conserva su SHA256 real con `source_invalid`. Ambos comandos aíslan estos fallos y continúan los demás sentidos. No se usa el orden de las features, no se rellenan huecos, no se infieren paraderos y nunca se confirma operación actual.

Para reproducir los artefactos guardados, exportar los blobs exactos del commit. `core.autocrlf=false` se limita a este comando; no cambia la configuración ni el checkout original. Desde la raíz del backend, en PowerShell:

```powershell
New-Item -ItemType Directory -Force .superpowers/sdd/2026-10-04-catalogo-historico | Out-Null
$archivePath = "$PWD/.superpowers/sdd/2026-10-04-catalogo-historico/source-lf.zip"
git -c core.autocrlf=false -C ../referencia-duitamap archive --format=zip --output="$archivePath" 3c09710127d387425898de578a0a91134b2f221e data
Expand-Archive -LiteralPath $archivePath -DestinationPath .superpowers/sdd/2026-10-04-catalogo-historico/canonical-lf-source
python -m tools.route_catalog audit --source .superpowers/sdd/2026-10-04-catalogo-historico/canonical-lf-source/data --output data/derived/catalog --evidence data/evidence/catalog/audited-evidence.json --source-commit 3c09710127d387425898de578a0a91134b2f221e
```

En Linux/macOS, usar el mismo `git -c core.autocrlf=false archive` con una ruta absoluta para `--output` y extraer con `python -m zipfile -e ARCHIVO.zip DIRECTORIO`. Para auditar otro directorio puede omitirse `--source-commit`: el catálogo deja `source.repository` y `source.commit` en `null`. La opción declara procedencia, no verifica por sí sola un repositorio; los artefactos publicados se verificaron contra los 52 blobs Git. El SHA256 de cada archivo siempre corresponde a los bytes realmente auditados.

La salida incluye `catalog.json`, informes JSON/Markdown por sentido y archivos `<id>-candidate.geojson` solamente para candidatos. El catálogo enlaza cada archivo con su SHA256 y conserva SHA256, fecha y licencia declarada del original. Los derivados mantienen la estructura A3 de `provenance` y propiedades, con `route_id`, `route_code` y `direction` añadidos para validar identidad. Los pendientes tienen `geometry: null`. Una auditoría posterior elimina archivos candidatos obsoletos; archivos ajenos se conservan.

Los destinos se validan antes de escribir: no pueden solaparse con el directorio fuente, alias de archivos fuente/evidencia, enlaces simbólicos ni archivos que deban reemplazarse por directorios. Se preparan todos los contenidos, se reemplaza cada archivo atómicamente y se publica el catálogo al final. No es una transacción de varios archivos; un fallo del sistema de archivos se informa con salida no cero y los consumidores deben verificar hashes.

## Evidencia explícita de red

La fecha y licencia ausentes quedan `null`, incluso en candidatos respaldados por evidencia. Una fecha declarada debe ser ISO UTC `YYYY-MM-DDTHH:mm:ss[.sss]Z` con día válido; una licencia declarada debe contener texto. Cadenas inválidas o vacías se exportan como `null` y ese sentido queda pendiente con `source_timestamp_invalid` o `source_license_invalid`, sin geometría. El informe detallado conserva los valores originales y el SHA256 de sus bytes. Declaraciones de otro tipo siguen siendo `source_invalid` por sentido mediante el lector original.

Una respuesta HTTP truncada o malformada durante la lectura se reintenta hasta tres veces y luego se registra como `retrieval_failed` para ese sentido. Los demás sentidos continúan y conservan la evidencia recuperada.

Cuando haya acceso autorizado a la API de OpenStreetMap:

```powershell
python -m tools.route_catalog collect-evidence --source .superpowers/sdd/2026-10-04-catalogo-historico/canonical-lf-source/data --output data/evidence/catalog
python -m tools.route_catalog audit --source .superpowers/sdd/2026-10-04-catalogo-historico/canonical-lf-source/data --output data/derived/catalog --evidence data/evidence/catalog/evidence.json --source-commit 3c09710127d387425898de578a0a91134b2f221e
```

El collector usa exclusivamente `urllib` de la biblioteca estándar. Cada petición tiene timeout de 10 segundos, como máximo tres intentos y respuesta limitada a 10 MiB. Consulta `/relation/<id>/history.json`, elige la última versión anterior o igual a la extracción y verifica `/relation/<id>/<version>.json` contra la entrada de history. Exige identidad de relación/ref, cobertura exacta de los IDs originales, roles `forward`/`backward`, restricciones `oneway` y una única solución continua por extremos exactos. Los miembros repetidos conservan sus ocurrencias. Relaciones anidadas y roles de way no soportados quedan pendientes.

Guarda `evidence.json`, `collect-report.json` y snapshots originales con URLs, versión, fecha y hashes. Las incidencias por sentido quedan en el informe. Un fallo de red no fabrica evidencia ni impide una auditoría offline posterior. El exit code cero significa que se escribió el informe, incluso si ningún sentido pudo recuperarse; consultar `summary` y los estados por sentido. La evidencia anterior se reemplaza por el nuevo subconjunto exitoso.

## Resultado disponible y límites

La auditoría offline guardada tiene **52 sentidos candidatos de 26 rutas**. Consume `data/evidence/catalog/audited-evidence.json`: 45 sentidos recuperados automáticamente de OSM y siete con revisión explícita de identidad por `ref` histórico ausente. Se conservan los resultados automáticos, snapshots y comprobación offline; ver [informe de recuperación](historical-recovery-2026-10-04.md). `catalog-order.json` conserva la evidencia A3 de la entrega inicial, que tenía dos candidatos y 50 pendientes. Todos los sentidos mantienen `operational_validity: unverified`; candidato significa consistencia geométrica histórica, no vigencia, acceso, horarios, tarifas o tiempos de viaje.

Los hashes de `a3-order.json` corresponden a los bytes CRLF del checkout original de Windows. Ese archivo, los derivados A3 previos y los originales permanecen intactos. Para `catalog-order.json` se comprobó igualdad estructural JSON y que el único cambio de bytes era CRLF→LF; conserva exactamente las ocurrencias, referencias históricas y hashes de orden. Su provenance registra hashes antiguos/nuevos, commit, método y pruebas de igualdad. Los 52 archivos auditados coincidieron byte por byte con los blobs del commit antes y después de la auditoría. El normalizador sigue rechazando hashes discrepantes; no normaliza fuentes durante la auditoría. Los artefactos de catálogo, esta evidencia y futuros snapshots tienen `.gitattributes -text` para conservar sus hashes en Windows/Linux.

Motivos nuevos estables del catálogo: `source_unreadable`, `source_invalid`, `route_ref_mismatch`, `metadata_ambiguous`, `evidence_invalid`. Se conservan los códigos del normalizador A3: `missing_order_evidence`, `source_reference_missing`, `source_hash_mismatch`, `no_segments`, `duplicate_source_id`, `invalid_source_id`, `invalid_reversal`, `unknown_source_id`, `incomplete_coverage`, `oneway_conflict`, `discontinuous_join`. El collector informa además errores de recuperación, versión histórica, identidad, cobertura, roles, continuidad o ambigüedad en `collect-report.json`.

Las pruebas están en `tests/route_catalog`, sin dependencias nuevas. Se verifican inventario, aislamiento de fallos, metadatos, hashes, evidencia, destinos, reemplazo de candidatos y transporte fixture. La validación inicial usó una fixture temporal de trabajo debido a restricciones del sandbox Windows. Tras habilitarse la ejecución sin ese sandbox, `python -m pytest -q` pasa con 212 pruebas y una omitida, incluidas las 39 del catálogo y las siete pruebas CLI antes bloqueadas; no se modificó el CLI A3.
