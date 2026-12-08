# Viajes con un transbordo

El planificador presenta hasta tres opciones en una misma lista. Cada tarjeta identifica las rutas y sentidos, indica si hay transbordo y muestra las caminatas y distancias en buseta. Cuando hay opciones verificadas de ambos tipos, la lista conserva la mejor de cada tipo. Se ordena por caminata total, cantidad de transbordos y distancia total en buseta, sin estimar tiempo ni espera.

Una opción con transbordo tiene cinco tramos dirigidos: caminar, primera buseta, caminar, segunda buseta y caminar. Cada buseta sigue su patrón histórico entre un abordaje y un descenso posterior. Los dos códigos de ruta son distintos. El proveedor peatonal comprueba los tres tramos, incluido el enlace entre busetas. Un cruce geométrico solo produce un candidato. Los puntos siguen siendo sugeridos y la operación actual queda para la última fase.

Se conserva la API directa y se añade una consulta combinada con el mismo cuerpo. La caminata máxima seleccionada se aplica por separado al inicio y al final. La caminata del transbordo tiene un límite inicial de 300 m. Cada caminata debe ajustar ambos extremos a no más de 15 m y conservar la geometría devuelta por el proveedor. Un fallo técnico al verificar un candidato se distingue de la ausencia de camino. Los viajes válidos siguen disponibles aunque parte de la búsqueda resulte incompleta.

El mapa usa dos colores para las busetas, línea discontinua para las caminatas y marcadores accesibles para los puntos de transbordo. Las coordenadas y los avisos de acceso se mantienen en detalles desplegables. Se reutilizan el catálogo, las búsquedas de lugares y el adaptador peatonal actuales.
