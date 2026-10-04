# Diseño inicial: rutas de transporte público de Duitama

Estado: propuesta arquitectónica; modelo de abordaje y descenso acordado con el usuario. La arquitectura completa y el plan de implementación quedan sujetos a revisión antes de desarrollar.

Decisión confirmada por el usuario: React + Vite para el frontend. TypeScript, React Leaflet y las demás herramientas descritas son la configuración técnica propuesta. Astro queda como alternativa futura para páginas informativas, sin condicionar el piloto.

Organización solicitada: dos repositorios GitHub, uno de frontend y otro de backend. Repositorios privados confirmados: `sergio1599/rutas-duitama-front` y `sergio1599/rutas-duitama-back`. La carpeta contenedora del workspace no será un tercer repositorio.

El repositorio frontend contendrá la aplicación React, pruebas de interfaz y su CI. El backend contendrá FastAPI, importación/auditoría de rutas, modelo de datos, migraciones, pruebas y documentación de arquitectura compartida. Los contratos HTTP se documentarán con OpenAPI desde el backend y se consumirán en una versión explícita desde frontend para evitar cambios incompatibles. Cada repositorio tendrá sus propios cambios, pull requests y despliegue. El clon `referencia-duitamap` permanece separado como fuente consultada.

## Objetivo y restricciones

Consultar alternativas entre un origen y un destino en Duitama, incluyendo caminatas, recorrido de buseta y hasta un transbordo. Priorizar software abierto, servicios gratuitos suficientes para un piloto, simplicidad y mantenibilidad. No presentar estimaciones como horarios confirmados.

## Modelo operativo acordado

Las personas hacen la parada a la buseta a lo largo del recorrido y solicitan el descenso de la misma manera. Existen paraderos, pero no son obligatorios ni deben provocar caminatas innecesarias.

El sistema combina paraderos conocidos con puntos sugeridos de abordaje y descenso sobre el recorrido. Ambos deben ser accesibles caminando y compatibles con el sentido de circulación. Un paradero tiene preferencia cuando aporta una ventaja práctica y supone una caminata similar; no desplaza automáticamente una alternativa más cercana.

Los puntos sugeridos no son paradas oficiales ni garantizan una detención exacta. La interfaz distingue ambos tipos. La información del usuario describe una práctica operativa; no demuestra que todos los segmentos admitan detención. Las restricciones conocidas deben excluir segmentos inadecuados; donde falte verificación se comunica esa incertidumbre.

## Arquitectura propuesta

- Frontend: React, TypeScript y Vite; Leaflet para mapa y geometrías.
- Backend: FastAPI, organizado en catálogo, planificación, geocodificación e importación.
- Persistencia: PostgreSQL y PostGIS, con índices espaciales y migraciones.
- Planificación: grafo dirigido sin horarios; búsqueda con estados que incluyan patrón de recorrido y número de transbordos.
- Caminatas: proveedor peatonal reemplazable mediante adaptador. OpenRouteService es candidato para el piloto sujeto a cuotas; Valhalla es candidato para autoalojamiento.
- Búsqueda: catálogo local de lugares y selección manual en mapa. Proveedor externo complementario reemplazable.
- Infraestructura candidata: frontend estático en Cloudflare Pages, API piloto en Render y PostGIS en Supabase. Los planes gratuitos tienen límites y no garantizan operación ilimitada.

No se requieren microservicios, cuentas de pasajeros ni seguimiento en vivo para el MVP.

## Revisión de la decisión de frontend

Revisión del 3 de octubre de 2026: se mantiene React + TypeScript + Vite como recomendación. La elección responde a la coordinación entre búsqueda, selección en mapa, alternativas y detalle del viaje, junto con una integración documentada mediante React Leaflet. No existe un requisito geoespacial que obligue a usar React, ni evidencia medida de que sea más rápido que Vue o Svelte para esta aplicación.

Se asume que no existe una preferencia técnica o experiencia previa del equipo que favorezca otro framework. Si el equipo domina Vue o Svelte, esa experiencia puede pesar más que la ventaja de integración considerada aquí.

| Alternativa | Ventaja para este proyecto | Coste o compromiso | Decisión |
|---|---|---|---|
| React + Vite | Componentes para coordinar controles y resultados; React Leaflet documenta el ciclo de vida de las capas | Hay que definir consulta de datos y límites entre estado de interfaz y mapa; los efectos mal usados pueden duplicar trabajo | Recomendada con las reglas siguientes |
| Vue 3 + Vite | Reactividad y componentes de archivo único; opción plenamente viable | Cambia las convenciones de implementación y exige elegir una integración con Leaflet; no aporta una función requerida que React no cubra | Alternativa cercana; preferible si el equipo ya domina Vue |
| Svelte + Vite | Componentes compilados y sintaxis concisa; opción viable | Necesita igualmente integrar el ciclo de vida del mapa y consultas; menor tamaño o mayor rapidez de esta aplicación no están medidos | Alternativa si las mediciones o experiencia del equipo la favorecen |
| TypeScript + Leaflet sin framework de UI | Menos dependencias para un visor sencillo | Sincronización manual de formularios, alternativas, panel móvil, errores y mapa | Reservar para un visor de alcance mucho menor |

### Configuración concreta

- React y TypeScript para la interfaz; Vite para desarrollo y compilación estática.
- Leaflet con React Leaflet, fijando versiones estables compatibles al implementar. React Leaflet es un puente: Leaflet dibuja las capas.
- TanStack Query para consultas al catálogo, búsqueda y planificación. Consumir AbortSignal en las peticiones, identificar cada consulta por sus parámetros e impedir que respuestas antiguas reemplacen el viaje actual. Configurar caché y reintentos según cada endpoint y sus cuotas.
- Estado local o reducer para origen, destino, modo de selección, alternativa elegida y panel. Incorporar un almacén global solo si aparece una necesidad demostrable.
- Estilos con CSS Modules y variables CSS compartidas; controles semánticos y accesibles. Seleccionar componentes adicionales solo cuando resuelvan una interacción concreta.
- Mantener una sola instancia de mapa durante la interacción. No recrearla al escribir o cambiar alternativas. Actualizar capas explícitamente y respetar qué propiedades son mutables en React Leaflet.
- Aislar el mapa detrás de un componente con datos y eventos propios del producto. Evitar que objetos Leaflet se propaguen por el estado de aplicación. Un cambio futuro a MapLibre requeriría adaptar ese módulo, no sería un reemplazo gratuito.
- El backend resuelve el viaje y devuelve sus tramos. El frontend presenta resultados y recoge interacciones; no replica el algoritmo de transporte.
- URL para enlaces compartibles iniciados por el usuario; evitar persistir o publicar su ubicación precisa automáticamente. Añadir un router de páginas cuando exista navegación que lo justifique.

### SPA y renderizado

La documentación de React recomienda considerar un framework que integre navegación y carga de datos. Para este MVP se elige deliberadamente una SPA con Vite: el centro del producto es un mapa interactivo en navegador y ya existe un backend separado. No hay un requisito actual de contenido indexable por ruta ni renderizado servidor que justifique Next.js. Si aparecen páginas públicas de rutas con objetivos SEO, se revisará su estrategia de renderizado.

La salida estática puede alojarse independientemente de la API. Una PWA instalable puede añadirse posteriormente; la instalación no convierte automáticamente la planificación en offline ni autoriza descargar teselas.

### Validación pendiente durante el piloto de interfaz

Esta revisión es documental y arquitectónica, no un benchmark. Probar en un teléfono Android de gama media, con red limitada: carga inicial, escritura en búsqueda, cambio rápido de origen/destino, selección de alternativas y movimiento del mapa. Medir JavaScript transferido, geometrías descargadas y respuesta a las interacciones antes de introducir optimizaciones. Comprobar navegación por teclado, estados de carga y error, geolocalización rechazada y lectura textual del itinerario.

No cargar todo el catálogo detallado al inicio. Mantener referencias estables para geometrías sin cambios, limpiar eventos al desmontar y verificar actualizaciones del mapa con pruebas de integración. El rendimiento depende del volumen de geometrías, capas, solicitudes y actualizaciones, además del framework.

Fuentes consultadas:

- React y Vite: https://react.dev/learn/build-a-react-app-from-scratch
- React Leaflet, ciclo de vida y límites: https://react-leaflet.js.org/docs/start-introduction/
- Vue: https://vuejs.org/guide/introduction.html
- Svelte: https://svelte.dev/docs/svelte/overview
- Cancelación de consultas: https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation
- Despliegue estático: https://vite.dev/guide/static-deploy.html

## Fuente y hallazgos

Repositorio: https://github.com/jhergon/jhergon.github.io

Copia inspeccionada: commit `3c09710127d387425898de578a0a91134b2f221e`, del 5 de octubre de 2016.

- 26 códigos de ruta y 52 archivos GeoJSON, dos por ruta.
- Operadores históricos registrados: Tundama, Cootraheroes y Tures.
- 2.596 apariciones de segmentos LineString y 464 apariciones de puntos.
- 47 identificadores de puntos únicos; 36 etiquetados como semáforos. No importarlos como paraderos.
- Exportaciones de octubre de 2016; no acreditan vigencia actual.
- Los archivos contienen vías fragmentadas; el orden del archivo no constituye una secuencia de viaje válida.
- Los GeoJSON declaran procedencia OSM y ODbL. La licencia general del código no se encontró en la revisión.

## Modelo de datos

- Empresa y ruta comercial.
- Patrón: sentido, variante, extremos, geometría dirigida y estado de validación.
- Segmento del patrón: secuencia, orientación, distancia acumulada y referencia a la fuente.
- Regla de detención: intervalo del patrón, permiso conocido de abordaje/descenso, fuente y estado de verificación.
- Paradero conocido: posición, nombre, fuente y verificación; asociación explícita con los patrones y sentidos aplicables.
- Lugar: posición y nombres alternativos para búsqueda.
- Versión del catálogo: procedencia, licencia, fecha, commit y validación.
- Información de servicio o frecuencia: opcional, con fuente y vigencia.

Los puntos flexibles se calculan para cada consulta, asociados a una posición a lo largo del patrón. No se almacenan automáticamente como paraderos. En recorridos que repiten una calle, la posición debe identificar la ocurrencia del segmento, no solo la coordenada.

## Flujo A → B

1. Resolver y validar origen y destino dentro de la cobertura.
2. Buscar segmentos cercanos y paraderos candidatos con PostGIS; la distancia recta solo filtra.
3. Generar varios candidatos flexibles por patrón, considerando accesos peatonales, cruces, lado de la vía y restricciones conocidas. La proyección geométrica más cercana no es necesariamente el mejor acceso.
4. Calcular caminatas sobre la red peatonal y descartar conexiones inviables.
5. Buscar recorridos directos donde la posición de abordaje preceda al descenso según la secuencia dirigida.
6. Buscar alternativas con un transbordo mediante conexiones peatonales válidas entre patrones. Un cruce de líneas en el mapa no prueba que exista un transbordo viable.
7. Recortar la geometría del bus sobre el recorrido validado, sin sustituirla por el camino vial más corto.
8. Clasificar alternativas por caminata y transbordos; incorporar tiempo únicamente cuando existan datos suficientes. Conservar alternativas no dominadas y mostrar hasta tres opciones distintas.
9. Presentar tramos, empresa, ruta, sentido, instrucciones, distancias, incertidumbres y versión del catálogo.

Sin horarios, el resultado es una alternativa espacial. La espera desconocida no se representa como cero. Si falla el proveedor peatonal, no se presenta una línea recta como una caminata validada.

## Interfaz

Campos de origen y destino, ubicación actual, selección manual, mapa y tarjetas de alternativas. Caminatas discontinuas y recorridos de bus continuos, acompañados de etiquetas. Distinguir «Paradero conocido» de «Punto sugerido para hacer la parada» y explicar el descenso flexible. Ofrecer estados claros de falta de cobertura y datos insuficientes.

## Piloto A3

A3-1 declara Cerro Pino → San Luis (36 segmentos y 10 puntos); A3-2 declara San Luis → Cerro Pino (33 segmentos y 8 puntos). Operador histórico: Tundama.

El piloto debe recuperar o reconstruir secuencia y orientación, detectar huecos y ramificaciones, y contrastar vigencia. Consultar las relaciones OSM referenciadas puede ayudar, pero no garantiza que sigan disponibles o completas. No completar huecos automáticamente mediante el camino más corto.

Criterios de aceptación:

- Cada sentido tiene una secuencia trazable, sin discontinuidades ocultas.
- Ambigüedades y diferencias con datos actuales están registradas.
- Ningún semáforo se convierte automáticamente en paradero.
- Los candidatos de abordaje y descenso respetan orden y acceso peatonal.
- Un paradero lejano no impide recomendar un punto flexible cercano y válido.
- Casos sin acceso o sin cobertura producen una respuesta explícita.
- No se afirma vigencia ni tiempo total sin evidencia.

## Fases y alcance

1. Normalización y auditoría A3.
2. Validación operativa y procedimiento reproducible de importación.
3. Catálogo de recorridos y planificación directa.
4. Interfaz móvil y hasta un transbordo.
5. Piloto en campo, medición de cuotas y publicación del catálogo validado.

Segunda versión: horarios/frecuencias completos, exportación GTFS validada, más transbordos, favoritos, editor de datos y accesibilidad verificada. Seguimiento en vivo solo con una fuente real de posiciones.

## Calidad y operación

Pruebas del sentido de circulación, bucles, repeticiones de segmentos, detención flexible, paraderos opcionales y transbordos inaccesibles. Integración con PostGIS, validación de contratos y prueba del flujo móvil. Lint, formato y compilación en CI; migraciones, variables de entorno, secretos solo en backend, límites de consultas y logs sin ubicaciones precisas del pasajero.

Conservar originales, publicar versiones validadas y poder volver a la versión anterior. Mantener atribución OSM y revisar las condiciones del proveedor de mapas y geocodificación antes de integrarlo. Nominatim público no admite autocompletado; las teselas públicas OSM no admiten descarga masiva/offline.

## Próximo paso

El [plan del piloto A3](../plans/2026-10-03-piloto-a3.md) está completado. La auditoría produjo candidatos históricos de ambos sentidos; su operación actual permanece sin verificar. Consultar los [resultados y límites](../data/a3-audit.md).

Los repositorios privados están preparados y el frontend React + Vite ya integra un explorador A3. El siguiente incremento amplía la interfaz al [catálogo histórico completo](2026-10-04-catalogo-historico-design.md), conservando los sentidos pendientes y la operación sin verificar. La API y el planificador siguen pendientes.
