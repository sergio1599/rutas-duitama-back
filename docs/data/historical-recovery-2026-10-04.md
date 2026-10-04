# Recuperación histórica — 4 de octubre de 2026

Se consultó la API oficial de OpenStreetMap para las 52 fuentes del commit `3c09710127d387425898de578a0a91134b2f221e`. El resultado auditado contiene **26 rutas y 52 sentidos candidatos geométricos**, sin originales modificados ni segmentos inventados. La operación actual sigue sin verificar.

## Evidencia conservada

- `data/evidence/catalog/evidence.json`: resultado automático original, 45 sentidos.
- `collect-report.json`: resultado original de los 52 intentos, incluidos los siete rechazos; no se alteró para aparentar recuperación automática completa.
- Snapshots `*-history.json` y `*-v*.json`: bytes de las respuestas de history y versión; hashes en la evidencia.
- `identity-review.json`: revisión explícita de los siete casos con `ref` ausente.
- `audited-evidence.json`: unión de los 45 resultados automáticos y siete revisados; entrada de la auditoría final.
- `verification.json`: resultado de replay offline sobre los 52 sentidos, hashes, cobertura, orientación e identidad de los derivados.
- `source-hashes.json`: hashes de las 52 fuentes canónicas antes de la recuperación.
- `review_identity.py` y `verify_recovery.py`: comprobaciones offline ejecutables conservadas junto a la evidencia.

## Siete etiquetas ausentes, no códigos contradictorios

El colector exige `ref` igual al código del archivo. En A7-2, B4-2, B6-1, B6-2, B7-1, B7-2 y C3-2 esa etiqueta está **ausente** en la versión histórica; no contiene otro código. Se conservó el rechazo automático y se comprobó cada caso separadamente:

1. Un único ID de relación de bus, idéntico en el original y en ambos snapshots.
2. Última versión visible anterior o igual a la fecha de extracción; snapshot de versión idéntico a su entrada de history.
3. Código explícito en las etiquetas del original; ningún código original contradictorio. Nombre histórico idéntico al del original y prefijo exacto del código.
4. Origen, destino y operador históricos coincidentes con los valores inequívocos del original.
5. Todos los miembros originales cubiertos, conservando repeticiones y orden histórico; una única orientación continua que respeta roles y `oneway`.

No se cambió ni relajó el colector o normalizador. Esta revisión queda documentada dentro de la procedencia de esos siete candidatos. No admite etiquetas `ref` vacías ni contradictorias.

## Reproducir la auditoría sin red

Exportar los bytes canónicos del commit como se explica en [historical-catalog.md](historical-catalog.md). Con el proyecto instalado según el README, ejecutar desde la raíz del backend, sustituyendo `CANONICAL_DIR` por el directorio de los GeoJSON exportados. Usar Python sin `-O`, ya que los scripts verifican mediante assertions:

```powershell
python data/evidence/catalog/review_identity.py --source CANONICAL_DIR
python -m tools.route_catalog audit --source CANONICAL_DIR --output data/derived/catalog --evidence data/evidence/catalog/audited-evidence.json --source-commit 3c09710127d387425898de578a0a91134b2f221e
python data/evidence/catalog/verify_recovery.py --source CANONICAL_DIR
```

Los snapshots guardados permiten repetir la comprobación sin nuevas consultas. Todos los candidatos mantienen `operational_validity: unverified`; no confirman paraderos, horarios, tarifas, servicio vigente o seguridad de ascenso y descenso.
