# Buscador origen–destino: viajes directos

Estado: diseño escrito aprobado por el usuario («Listo, vamos con eso»). El plan de implementación se revisa por separado antes de ejecutar. Fecha: 4 de octubre de 2026.

## Intención y acuerdos

El pasajero quiere saber qué buseta puede acercarlo desde un origen hasta un destino en Duitama. Se usarán los 26 recorridos comerciales y sus 52 sentidos históricos auditados. La validación de operación actual se deja como última tarea por instrucción del usuario; no bloqueará el desarrollo, pero los resultados seguirán siendo experimentales e históricos.

La primera entrega resuelve una sola buseta, con caminata de acceso y salida. Los transbordos vienen después. Los paraderos no obligarán a caminar hasta ellos. No se convierten los puntos de la fuente, incluidos semáforos, en paraderos.

Se usará sugerencias automáticas de dirección o lugar y selección de puntos en el mapa, combinación incluida en el diseño aprobado.

## Enfoques considerados

1. **API Python y catálogo en memoria — recomendado para esta entrega.** React recoge puntos y muestra resultados; FastAPI valida y planifica. Conserva el backend como dueño del algoritmo sin exigir provisionar una base de datos para 52 sentidos.
2. **Planificación íntegra en el navegador.** Facilita una demo estática, pero necesita descargar los trazados y llevar el algoritmo al frontend; las claves de servicios externos tampoco pueden protegerse allí. Se descarta para el producto.
3. **API con PostGIS desde el inicio.** Mantiene la arquitectura final propuesta y facilita consultas espaciales a mayor escala, pero añade instalación, migraciones y operación antes de que exista la primera consulta funcional. Se aplaza; el repositorio de patrones tendrá una interfaz sustituible.

Esta propuesta ajusta la secuencia del diseño inicial: API y planificación directa primero; PostGIS después cuando sea necesario. No incorpora cuentas, seguimiento en vivo, publicación ni despliegue.

## Flujo para el pasajero

1. Cambiar entre «Planear viaje» y el explorador existente, conservando una única instancia del mapa.
2. Elegir origen y destino mediante sugerencias textuales tras 400 ms, mínimo tres caracteres, máximo cinco resultados, clic en el mapa o ubicación actual solicitada voluntariamente. La geolocalización rechazada deja disponibles los otros métodos.
3. Confirmar el lugar entre los resultados; escribir un nombre no basta para fijar coordenadas. Editar el texto invalida esa selección y los itinerarios anteriores. Las sugerencias reutilizan `/places/search`; elegir una sugerencia requiere después Confirmar origen/destino.
4. Pulsar «Buscar viaje», con ambos puntos confirmados. El formulario permite intercambiarlos y elegir caminata máxima por extremo: 300, 500 u 800 metros; valor inicial 500.
5. Ver hasta tres alternativas con ruta, operador si está documentado, sentido, puntos sugeridos, distancias de caminata y bus y aviso histórico. Elegir una alternativa muestra sus tres tramos y el texto equivalente.

No se muestra tiempo total, espera, tarifa ni frecuencia. No se promete una detención exacta ni la seguridad del punto sugerido. La distancia peatonal procede de una ruta calculada sobre red; su cálculo no acredita accesibilidad o seguridad actuales.

## Responsabilidades y datos

- **Repositorio de patrones:** carga el catálogo y valida hashes, identidad y geometrías auditadas al iniciar la API. Indexa segmentos por patrón y conserva su posición acumulada. Un catálogo incompatible impide iniciar el planificador; no produce resultados silenciosamente incompletos.
- **Planificador puro:** encuentra y recorta recorridos dirigidos, conserva ocurrencias de calles repetidas y compara alternativas. No depende de FastAPI, HTTP ni de un proveedor concreto.
- **Adaptador peatonal:** calcula caminos entre extremos y puntos de acceso; valida dirección, extremos, distancias y geometrías recibidas. Nunca sustituye un fallo por una recta.
- **Adaptador de lugares:** devuelve nombres y coordenadas para confirmar. La búsqueda se centra en la cobertura del catálogo y no convierte una coincidencia textual en itinerario.
- **API:** valida entradas, aplica presupuestos de consulta, expone contrato versionado y traduce fallos de proveedores.
- **Frontend:** formulario, selección de puntos, carga/cancelación, alternativas y capas. No duplica el algoritmo de transporte.

Se propone openrouteservice para búsqueda textual y caminatas mediante dos adaptadores independientes. La clave vive exclusivamente en el backend. La integración requiere una clave configurada y verificar respuestas reales para Duitama; no se supone que ya haya credenciales ni cobertura completa. Pruebas y desarrollo del algoritmo usan respuestas controladas claramente separadas del modo real. Sin clave, la API informa servicios no configurados; no presenta itinerarios simulados como reales.

No se usa el Nominatim público como servicio de autocompletado. Si posteriormente se quiere otro proveedor, se cambia su adaptador y se revisan sus condiciones, sin alterar el planificador.

## Búsqueda directa

Cada posición en un patrón se identifica por índice de segmento, fracción y distancia acumulada. Dos posiciones con iguales coordenadas pueden representar momentos distintos del recorrido. No se cierra artificialmente un recorrido ni se supone que el vehículo repite una vuelta.

1. Filtrar segmentos cuya distancia geométrica al origen o destino esté dentro del límite peatonal; la distancia recta solo es una cota de descarte.
2. Generar proyecciones y vértices cercanos, conservando ocurrencias distintas. Para cada extremo y patrón conservar hasta seis posiciones, ordenadas por distancia recta y posición acumulada. Es una búsqueda acotada, no una prueba de exhaustividad.
3. Formar pares donde el abordaje precede estrictamente al descenso y el tramo de bus tiene al menos 25 metros. Excluir los intervalos con prohibición conocida explícita de subida o bajada. La ausencia de reglas se marca como detención no verificada, no como permiso confirmado.
4. Ordenar los pares por suma de cotas peatonales, longitud de bus y claves estables. Antes de consultar al proveedor conservar como máximo doce pares globales, con máximo dos por sentido, para limitar coste. El presupuesto máximo es de 24 solicitudes peatonales, con concurrencia máxima cuatro, timeout por solicitud y deadline global de 30 segundos.
5. Comprobar las caminatas dirigidas origen→abordaje y descenso→destino. Cada una debe cumplir la distancia máxima seleccionada. El extremo peatonal debe quedar a no más de 15 metros de su posición en el patrón; se representa explícitamente cualquier diferencia, sin inventar un conector transitable. La tolerancia no prueba que se pueda cruzar la vía: todos los resultados mantienen `access_validity: unverified`, con aviso de acceso y detención sin confirmar. Más de 15 metros descarta el par.
6. Recortar la geometría original de bus entre las dos posiciones, con interpolación en los segmentos extremos y todos los vértices intermedios. No calcular otro camino vial para la buseta.
7. Eliminar duplicados por patrón y posiciones, descartar alternativas dominadas en caminata y distancia de bus, y ordenar por caminata total, distancia de bus y claves estables. Mostrar como máximo una alternativa por sentido y hasta tres en total; no denominarla «más rápida».

El radio, número de candidatos, presupuesto y tolerancia son decisiones propuestas del piloto, configurables en backend dentro de límites fijos. El frontend no puede aumentar el presupuesto. Cuando se descarten candidatos por límites, la respuesta indica `search_limited: true`. Ningún resultado vacío afirma que no exista transporte: significa que no se encontró una alternativa directa en la búsqueda realizada.

## Contrato HTTP propuesto, versión 1

FastAPI publicará OpenAPI; los tipos del frontend y fixtures se contrastarán con ese contrato. Las coordenadas se nombran `{lat, lon}`; las geometrías GeoJSON usan `[lon, lat]`.

- `GET /api/v1/health`: estado de API, disponibilidad de proveedores y versión/hash del catálogo; sin claves.
- `POST /api/v1/places/search`: `{query}` de 3–120 caracteres; devuelve hasta cinco `{id, label, point}`. Las coordenadas se validan otra vez al planificar; un ID externo no autoriza rutas ni URLs arbitrarias.
- `POST /api/v1/journeys/direct`: `{origin, destination, max_walk_m}`; límites finitos de latitud/longitud y `max_walk_m` en 300/500/800. Devuelve versión/hash del catálogo, `operational_validity: unverified`, `search_limited`, `provider_incomplete` e `alternatives`.

Cada alternativa contiene ID, patrón/sentido, operador nullable, abordaje/descenso con posición de patrón y `kind: suggested`, `stopping_validity: unverified`, `access_validity: unverified`, distancias y tres tramos `walk / bus / walk`. Cada tramo incluye geometría, distancia y procedencia; caminatas incluyen proveedor y bus incluye hashes del catálogo/patrón. Las diferencias entre extremos peatonales y posiciones de patrón se incluyen como distancias de separación y coordenadas, no como tramos transitables. No hay campos de tiempo o coste ficticios.

Errores: 422 entrada inválida; 503 proveedor ausente o no disponible para una consulta; 504 deadline agotado sin alternativa comprobada. Fuera del sobre espacial del catálogo ampliado 800 metros se devuelve un estado de cobertura explícito. Ese sobre no se presenta como límite administrativo de Duitama. Origen/destino separados menos de 25 metros producen «Los puntos están demasiado cerca para buscar un viaje en buseta».

Si algunos candidatos fallan y quedan alternativas comprobadas, se devuelven con `provider_incomplete: true`. Si no quedan alternativas y hubo fallos, se informa de datos insuficientes o error de proveedor, nunca de ausencia de transporte. Si todos los pares comprobados fallan por distancia o falta de camino, devolver lista vacía con el mensaje de búsqueda directa limitada que corresponda.

## Interfaz, fallos y privacidad

El modo origen/destino controla qué marcador se mueve. La selección mediante teclado tendrá una alternativa textual; no se obliga a clicar un mapa para completar el flujo. Resultados y errores tienen mensajes accesibles. El mapa se adapta al itinerario seleccionado sin recrearse; caminatas discontinuas y bus continuo, con etiquetas además de color.

Cambiar cualquier entrada cancela consultas en curso y retira itinerarios anteriores. Cada respuesta pertenece a su consulta; respuestas tardías no restauran resultados obsoletos. Caída de API no impide consultar el explorador histórico estático. Caída del buscador textual mantiene selección manual, pero planificar necesita el proveedor peatonal.

CORS admite únicamente orígenes configurados; no se incluyen claves en Vite, respuestas ni logs. No registrar cuerpos, coordenadas, consultas de direcciones ni URL con clave. La caché de proveedor queda acotada, en memoria, durante cinco minutos y sin persistencia del viaje. No guardar ubicación en URL ni almacenamiento local automáticamente. Al buscar se comunica que los servicios de cálculo reciben los puntos necesarios.

## Pruebas y aceptación

- Geometría: circulación inversa rechazada, bucles, calle repetida con ocurrencias distintas, interpolación y recorte exacto, posición al final, segmentos degenerados y coordenadas inválidas.
- Planificación: varias alternativas, caminata máxima por extremo, punto flexible próximo sin imponer paradero, reglas de prohibición, falta de cobertura, límites agotados y resultados deterministas.
- Proveedores: sin clave, timeout, 429, error, ruta imposible, respuesta malformada, extremos desviados y caminata demasiado larga. Fallo nunca genera una recta o tiempos inventados.
- Contrato y API: validación, procedencia, CORS, presupuestos, errores diferenciados y ausencia de ubicaciones/claves en logs.
- Frontend y navegador móvil/escritorio: búsqueda y confirmación, mapa, ubicación denegada, intercambio, teclado, elección de alternativa, respuestas tardías, proveedor caído y explorador preservado.
- Datos reales: cargar los 52 sentidos auditados y comparar recortes con sus geometrías. La prueba de integración real con proveedor se registra separadamente; no sustituye las fixtures ni confirma servicio actual.

La entrega solo se declara funcional en modo real tras configurar y comprobar búsqueda y caminatas reales en Duitama. La preparación de esa clave puede requerir una acción del usuario en la cuenta del proveedor. La validación operativa de rutas continúa al final, según lo acordado.

## Entrega y pasos posteriores

Tras aprobar este diseño escrito se preparará el plan de implementación con contrato, backend, frontend y revisión integrada. Los cambios se publicarán como PR en ambos repositorios, conservando CI y la evidencia histórica. No se integrará ni desplegará automáticamente.

Después: viajes con un transbordo, evaluación de rendimiento y necesidad de PostGIS, y finalmente validación de recorridos actuales. Cambiar de proveedor, publicar la aplicación o activar servicios de pago requiere una decisión concreta aparte.

## Fuentes consultadas

- FastAPI: OpenAPI, validación y documentación automática: https://fastapi.tiangolo.com/features/
- openrouteservice: API y obtención de clave: https://api.openrouteservice.org/ y https://openrouteservice.org/log-in/
- Límites de openrouteservice (revisar al configurar, no se fijan cuotas comerciales en esta propuesta): https://openrouteservice.org/restrictions/
- Política de Nominatim público; no admite autocompletado: https://operations.osmfoundation.org/policies/nominatim/
- Diseño previo del proyecto: ../../architecture/2026-10-03-rutas-duitama-design.md

Actualización UX aprobada 2026-10-05: tarjetas compactas con ruta/operador/sentido y tres distancias, detalles nativos de coordenadas y acceso. Aviso histórico compartido una sola vez. GPS/mapa conservan sus coordenadas; /places/reverse ofrece solo etiqueta aproximada de dirección/calle a no más de 100 m (distancia geométrica independiente). Fallo o ausencia de etiqueta conserva Mi ubicación/Punto seleccionado. Edición, intercambio y desmontaje cancelan respuestas antiguas.
