# Rutas Duitama — Backend

Herramienta local para auditar los datos históricos de rutas en Duitama, Boyacá. Lee GeoJSON, informa conectividad y anomalías y reconstruye geometría únicamente con evidencia explícita de orden ligada a los bytes del origen.

El catálogo completo incluye 26 rutas y 52 sentidos geométricos históricos de 2016, respaldados por snapshots de OpenStreetMap y auditoría offline. Se recuperaron 45 automáticamente y siete mediante revisión documentada de identidad por etiquetas `ref` ausentes. Su operación actual sigue sin verificar. Ver [informe de recuperación](docs/data/historical-recovery-2026-10-04.md). La API, base de datos y planificador se implementarán después. No hay despliegue activo.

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

Los cambios se trabajan en ramas y pull requests con alcance y comprobaciones. El contrato HTTP futuro se documentará con OpenAPI y se coordinará con el frontend. Credenciales y variables locales quedan fuera del repositorio.
