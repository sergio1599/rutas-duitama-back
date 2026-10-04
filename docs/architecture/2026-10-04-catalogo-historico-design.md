# Catálogo histórico de rutas — diseño aprobado

El usuario aprobó implementar el catálogo completo antes del planificador y mostrar los sentidos pendientes. La fuente fijada en `3c09710127d387425898de578a0a91134b2f221e` contiene 26 rutas y 52 sentidos. No demuestra operación actual.

Auditar todos los originales sin modificarlos. Reutilizar lector, topología y normalizador A3, conservando compatibilidad de su CLI. Recuperar evidencia histórica mediante un comando de red explícito; la auditoría consume evidencia guardada y funciona offline. Solo una relación histórica anterior o igual a la extracción, compatible con todos los segmentos, orden y orientaciones, puede producir geometría. Conservar URL/versiones/hash/evidencia; ante ausencia o ambigüedad exportar pendiente sin inventar enlaces.

El catálogo incluye todos los sentidos, nombre de ruta, extremos y operador históricos, procedencia, estado y motivos. Los candidatos tienen archivo y SHA256; los pendientes no tienen geometría utilizable. Una fuente malformada afecta ese sentido, no impide informar los demás. La salida debe rechazar colisiones con fuentes/evidencia y no conservar candidatos obsoletos como utilizables.

Frontend React/Vite consume catálogo y derivados locales ligados a un commit backend. Dos selectores nativos, ruta y sentido, orden natural por letra/número; selección inicial A3-1. Una instancia de mapa y una sola línea, retirada durante carga/error/pendiente. Metadatos de pendientes visibles con explicación; no se confunden con errores de red. No descargar todas las geometrías. Preservar cancelación/identidad de solicitudes, reintento, encuadre, atribución, teclado, móvil y base Vite.

Aviso histórico persistente y operación actual sin confirmar. Abordaje/descenso flexible explicado sin inferir paraderos. Sin planificador, API, base de datos, geocodificación, merge automático o despliegue. Dos PR hacia main cuando la red permita publicación. Tests bloquean solicitudes externas. Recuperación de evidencia y verificaciones imposibles por sandbox se informan como pendientes, nunca como aprobadas.
