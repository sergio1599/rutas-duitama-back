# Rutas Duitama · Backend

Este repositorio contiene la API del planificador en FastAPI y las herramientas de auditoría del catálogo histórico. La API se publica en AWS Lambda detrás de API Gateway. El [frontend](https://github.com/sergio1599/rutas-duitama-front) tiene su propio repositorio.

## Puesta en marcha

- Crea y activa un entorno virtual con `python -m venv .venv`. Instala la API y las dependencias de prueba con `python -m pip install -e '.[api,dev]'`. CI usa Python 3.10 y 3.13.
- Sigue el [README](README.md#arranque-local-de-la-api-windowspowershell) para preparar un `.env` local a partir de `.env.example`, configurar `ORS_API_KEY` y autorizar el origen exacto del frontend en `API_ALLOWED_ORIGINS`. Mantén las credenciales fuera de Git, del frontend y de los logs.
- Arranca la API con `python -m uvicorn rutas_duitama.api.app:create_app --factory --host 127.0.0.1 --port 8000 --env-file .env --no-access-log`. Comprueba `/api/v1/health` para ver el estado del catálogo y de los proveedores.
- Para usar Valhalla local, instala también el extra `local-walking` con Python 3.12 o posterior y configura `VALHALLA_CONFIG` según el README.

## Dónde trabajar

- `rutas_duitama/api/` contiene los endpoints y sus esquemas. Si cambias el contrato HTTP, actualiza el [OpenAPI y los ejemplos](docs/contracts/direct-planner-v1/) y comprueba la compatibilidad con el frontend.
- `rutas_duitama/planner.py`, `planning.py` y `transfers.py` contienen el cálculo de opciones. `rutas_duitama/providers/` contiene las integraciones de lugares y caminatas. Usa los proveedores simulados en las pruebas.
- `tools/` contiene los comandos de auditoría. Conserva la procedencia, los hashes y la atribución del catálogo en `data/derived/catalog/`. Usa el [procedimiento de auditoría](docs/data/historical-catalog.md) para actualizarlo.
- `infra/` y [`.github/workflows/deploy-aws.yml`](.github/workflows/deploy-aws.yml) describen el despliegue. Consulta la [guía de AWS](infra/aws-lambda-deployment.md) para cambios de infraestructura o configuración.

## Verificación y entrega

- Ejecuta `python -m pytest -q`. Para revisar el contrato exportado, ejecuta `python -m pytest tests/api/test_app.py::test_schema_and_catalog_version_match -q`. Para cambios en el grafo empaquetado, ejecuta `python -m tools.verify_walking_graph` con Valhalla instalado.
- Si cambias la búsqueda o el cálculo de viajes, valida el flujo con el frontend y conserva la distinción entre trazados históricos y operación actual sin verificar.
- Usa ramas descriptivas, commits convencionales y PR hacia `main`. GitHub Actions despliega el backend desde `main` cuando cambian las rutas de código, datos o infraestructura que vigila el workflow.
