# Red peatonal de Duitama

Grafo generado con Valhalla 3.9.3 a partir del extracto de Colombia descargado
de [Geofabrik](https://download.geofabrik.de/south-america/colombia.html) el
9 de diciembre de 2026. SHA256 del extracto
`23dfdb4bd8b9a96ff06a3150f6ac7c7e4cde958571560db35218971136e0341a`.

El recorte abarca `-73.075,5.780,-72.981,5.864` (oeste, sur, este, norte).
Se conservaron las vías que tocan el recorte, sus nodos completos y las
restricciones de giro con un nodo en el recorte.

Datos © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright),
disponibles bajo [ODbL](https://opendatacommons.org/licenses/odbl/1-0/).

En Render, usar Python 3.13, instalar con
`python -m pip install '.[api,local-walking]'` y configurar
`VALHALLA_CONFIG=data/walking/valhalla.json`. La ruta al grafo se resuelve
desde la raíz del repositorio. Mantener `ORS_API_KEY` para buscar lugares.
