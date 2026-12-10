# Backend AWS para el frontend Amplify

El frontend permanece en Amplify Hosting. Este repositorio despliega la API
FastAPI existente como una función AWS Lambda detrás de una API HTTP de API
Gateway. La función se mantiene sin Function URL.
La función conserva el catálogo histórico y el grafo peatonal Valhalla incluidos
en este repositorio. La búsqueda de lugares requiere que `ORS_API_KEY` se
configure directamente en la consola de Lambda después del primer despliegue.

## Requisitos de despliegue

- Un entorno Linux x86_64 con Python 3.12 y Make para construir el paquete.
- Permisos de AWS para configurar la función Lambda y su política de invocación.
- Cuenta AWS y región `us-east-2` seleccionada.
- Este repositorio en el commit que se desea desplegar.

No se debe crear una variable `ORS_API_KEY` en la plantilla, en GitHub Actions,
ni en los artefactos. La clave se introduce como variable segura directamente
en la consola de Lambda.

## Configuración inicial de Lambda

En `rutas-duitama-planner-api`, configurar Python 3.12 (x86_64), handler
`rutas_duitama.lambda_handler.handler`, 2048 MB de memoria y 60 segundos de
timeout. Añadir `CATALOG_DIRECTORY=/var/task/data/derived/catalog` y
`VALHALLA_CONFIG=/var/task/data/walking/valhalla.json`.

El paquete Linux usa las dependencias nativas de Valhalla. El build elimina
los ejecutables de línea de comandos porque la API usa únicamente el binding
Python `Actor`. Verificar `/api/v1/health` con una invocación privada antes de
exponer la función.

Configurar concurrencia reservada de 2 para la función. Desplegar la plantilla
`infra/planner-gateway.yaml` con CloudFormation en `us-east-2`. La salida
`PlannerApiUrl` es el punto de entrada para Amplify. FastAPI administra CORS:
conserva el origen exacto de producción y acepta previews bajo el dominio de
esta app Amplify. La plantilla declara rutas `OPTIONS` para que la Lambda
responda las solicitudes previas del navegador. El gateway limita el tráfico
por ruta y solo puede invocar los endpoints que expone la app.
Los límites son objetivos de tráfico y pueden devolver HTTP 429. Configurar
una alerta de presupuesto en AWS para vigilar el gasto.

## Activar la búsqueda de lugares

En AWS Lambda, abrir la función `rutas-duitama-planner-api`, ir a
**Configuration → Environment variables → Edit** y añadir `ORS_API_KEY` con la
clave existente del proveedor ORS. Guardar y esperar a que la configuración se
publique. La clave no debe copiarse a esta documentación ni al repositorio.

La función ya lleva `CATALOG_DIRECTORY` y `VALHALLA_CONFIG`. Mantener
`API_ALLOWED_ORIGINS=https://rutas-duitama-front.amplify.app` para el dominio
de producción. Las URLs de preview se autorizan mediante una expresión
anclada al dominio `--rutas-duitama-front.amplify.app`; no se usa `*`.

## Actualizaciones desde GitHub

El workflow `.github/workflows/deploy-aws.yml` construye el paquete Linux en
GitHub Actions, actualiza el código de `rutas-duitama-planner-api` y despliega
la plantilla `infra/planner-gateway.yaml` al stack
`rutas-duitama-planner-gateway` en `us-east-2`. La función debe existir y tener
configurados el handler y las variables antes de conectar el frontend. Los
cambios al workflow o a la plantilla también disparan el despliegue al llegar
a `main`.

Configurar un rol IAM de despliegue con el proveedor OIDC de GitHub. Restringir
la confianza a la rama `main` y la audiencia a `sts.amazonaws.com`. La política
acotada para el rol está en `infra/github-actions-deploy-policy.json`: permite
actualizar solo esta Lambda, este stack y el API Gateway existente. Añadirla
como política inline del rol `rutas-duitama-github-deploy`. Guardar el ARN en
la variable de repositorio `AWS_PLANNER_DEPLOY_ROLE_ARN`. El workflow se omite
mientras esa variable esté vacía.

## Conectar Amplify

En AWS Amplify, abrir la app de producción y entrar en **App settings → Environment
variables**. Establecer `VITE_API_BASE_URL` con `PlannerApiUrl`, conservando
la barra final que espera el frontend. Guardar y desplegar de
nuevo la rama de producción para reconstruir los assets Vite con la URL nueva.

## Comprobaciones tras desplegar

Usando el valor real de `PlannerApiUrl`:

```powershell
Invoke-RestMethod -Method Post `
  -Uri ($PlannerApiUrl.TrimEnd('/') + '/api/v1/places/search') `
  -ContentType 'application/json' `
  -Body '{"query":"Éxito Duitama"}'
```

Después validar desde el dominio Amplify: sugerencias de lugares, una ruta a pie
directa, una con transbordo si existe, CORS y el mapa en ambos temas. El endpoint
es público como la SPA; el límite de concurrencia reduce presión sobre el
proveedor, pero no sustituye autenticación ni control de abuso. Vigilar métricas
y costos de Lambda y Function URL. No eliminar el despliegue anterior de Render
hasta que estas comprobaciones sean satisfactorias.
