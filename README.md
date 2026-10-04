# Rutas Duitama — Backend

Herramienta local para auditar los datos históricos de A3 en Duitama, Boyacá. Lee GeoJSON, informa conectividad y anomalías y reconstruye geometría únicamente con evidencia explícita de orden ligada a los bytes del origen.

El piloto ya incluye auditoría y pruebas automáticas. Ambos sentidos tienen candidatos geométricos de 2016 con evidencia histórica; su operación actual sigue sin verificar. La API, base de datos y planificador se implementarán después. No hay despliegue activo.

Requiere Python 3.10 o posterior; la ejecución usa solamente la biblioteca estándar. Desde este repositorio, en PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tools.a3_audit --source ../referencia-duitamap/data --output data/derived/a3/no-evidence
.\.venv\Scripts\python.exe -m tools.a3_audit --source ../referencia-duitamap/data --output data/derived/a3 --evidence data/evidence/a3-order.json
```

En Linux/macOS, sustituir `.\.venv\Scripts\python.exe` por `.venv/bin/python`. CI instala el paquete y ejecuta pytest en Python 3.10 y 3.13. Las pruebas sintéticas funcionan sin datos externos; las históricas se omiten explícitamente cuando falta la copia hermana.

La fuente se conserva en `../referencia-duitamap`, desde [jhergon/jhergon.github.io](https://github.com/jhergon/jhergon.github.io), commit `3c09710127d387425898de578a0a91134b2f221e`. No se incluye aquí ni se modifica. Los GeoJSON declaran datos OpenStreetMap bajo ODbL. El [manifiesto](data/manifests/a3.json) conserva commit, hashes y atribución; esa declaración no determina la licencia del código.

Consultar [uso, resultados y límites](docs/data/a3-audit.md), [arquitectura](docs/superpowers/specs/2026-10-03-rutas-duitama-design.md) y [plan del piloto](docs/superpowers/plans/2026-10-03-piloto-a3.md). El [frontend previsto](https://github.com/sergio1599/rutas-duitama-front) usa React + Vite.

El abordaje y descenso serán flexibles a lo largo del recorrido; los puntos sugeridos no serán paradas oficiales ni garantizarán detención exacta. Los puntos históricos, incluidos semáforos, conservan sus etiquetas y no se importan automáticamente como paraderos. No se afirman vigencia, tarifas, horarios ni tiempo total sin evidencia actual.

Los cambios se trabajan en ramas y pull requests con alcance y comprobaciones. El contrato HTTP futuro se documentará con OpenAPI y se coordinará con el frontend. Credenciales y variables locales quedan fuera del repositorio.
