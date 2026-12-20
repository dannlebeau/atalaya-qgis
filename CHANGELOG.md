# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato sigue [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) y el proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

## [0.7.3] - 2026-12-19

### Fixed

- Mapa para imprimir: la unidad del diseño usa `Qgis.LayoutUnit.Millimeters`, la enumeración con alcance que piden Qt6 y QGIS 4, en vez de `QgsUnitTypes.LayoutMillimeters`. Lo marcaba la revisión de compatibilidad con Qt6 de plugins.qgis.org.

## [0.7.2] - 2026-12-19

### Security

- Las descargas solo abren URL `https`: cualquier otro esquema (`file:`, `http:` u otros) se rechaza antes de abrirlo. Lo pedía el análisis de seguridad de plugins.qgis.org (Bandit B310).

## [0.7.1] - 2026-12-19

### Changed

- Licencia GPL-2.0-or-later (antes sin licencia), para publicar en el repositorio oficial de complementos de QGIS. El texto está en `LICENSE` y va también dentro del ZIP.
- El código público de cada versión se publica en [dannlebeau/atalaya-qgis](https://github.com/dannlebeau/atalaya-qgis), y el metadata del plugin (`repository` y `tracker`) apunta ahí. Esa copia lleva solo el plugin, la licencia, un README propio y este archivo, sin referencias a documentos internos.

## [0.7.0] - 2026-12-19

### Added

- Cómo citar: bajo el pie del panel, la referencia del plugin en formato APA 7 (autor, año, versión, editor y enlace) y un enlace "Copiar" que la deja en el portapapeles en texto plano. El README la incluye en una sección propia.

## [0.6.0] - 2026-12-19

### Added

- Multiamenaza: rama nueva en el árbol del panel con las amenazas que se juntan, las manzanas por número de amenazas, el límite comunal y el mapa para imprimir. Superpone las zonas de las fichas de tsunami (la principal), aluvión e incendio forestal (la franja completa) y dice cuántas y cuáles alcanzan cada lugar, sin pesos, con la superficie y la población de cada combinación. Una amenaza que no aplica a la comuna queda como "no aplica". La ficha enlaza la de cada amenaza y no calcula un tiempo para salir propio, porque cada amenaza obliga a salir en otra dirección.
- Multiamenaza calcula las amenazas que falten con los ajustes actuales, cada una en su subcarpeta, y usa las que ya estén calculadas con los mismos ajustes; al terminar, las tres quedan calculadas en sus ramas.

### Fixed

- El aviso de tsunami para una comuna sin costa escribía el nombre de la comuna en mayúsculas.

## [0.5.0] - 2026-12-19

### Added

- Incendio forestal: rama nueva en el árbol del panel con la franja de interfaz, la vegetación combustible, el tiempo para salir caminando, el límite comunal y el mapa para imprimir. La vegetación combustible son los árboles, matorral y pastizal de ESA WorldCover 2021 (10 m) en manchas de 50 ha o más; la franja es esa vegetación y el terreno a 400 m o menos de ella, en tramos de 0 a 30, 30 a 100 y 100 a 400 m. Población por tramo, tiempo, ficha, mapa y registro, como en las otras amenazas.
- Ajustes del incendio: ancho de la franja y mancha mínima de vegetación.
- Fuente nueva: ESA WorldCover 10 m 2021 v200 (CC BY 4.0), leída directo de AWS Open Data.

### Changed

- El pie del mapa para imprimir ya no nombra solo al SHOA y a SENAPRED: dice que no reemplaza los estudios oficiales de cada amenaza.

## [0.4.1] - 2026-12-19

### Changed

- Plan: queda confirmada la medición de la zona de aluvión (altura en línea recta hasta la quebrada más cercana, hasta 300 m, entre 5 m bajo y 5 m sobre ella, y sin reanudar una quebrada detenida).

## [0.4.0] - 2026-12-19

### Added

- Aluvión: rama nueva en el árbol del panel con la zona de aluvión, las quebradas aluvionales, el tiempo para salir caminando, el límite comunal y el mapa para imprimir. Las quebradas se trazan con el relieve Copernicus y cuentan las que tienen cuenca de 0,1 km² o más, índice de Melton de 0,3 o más y pendiente de 2° o más; la zona es el terreno a 5 m o menos de la quebrada más cercana. Población, tiempo, ficha, mapa y registro, como en tsunami.
- Ajustes del aluvión: altura sobre la quebrada, cuenca mínima e índice de Melton.

### Changed

- Cada amenaza tiene su propio cálculo y resultado: cambiar de amenaza no mezcla capas ni ajustes. La carpeta de cada resultado lleva el nombre de la amenaza.

## [0.3.1] - 2026-12-19

### Changed

- La capa "Minutos caminando para salir de la zona" pasa a llamarse "Tiempo para salir caminando de la zona", y su ayuda en el panel explica qué muestra: los minutos para salir de la zona caminando por las calles a paso normal.

## [0.3.0] - 2026-12-19

### Added

- Selector de región, provincia y comuna en cascada. Las regiones van de norte a sur y cada lista muestra solo lo de la anterior, con "Todas" arriba. Si se escribe la comuna directamente, la región y la provincia se completan solas.

## [0.2.1] - 2026-12-19

### Fixed

- El panel no cargaba nada si la comuna se escribía a mano ("Arica", "Valparaiso") en vez de elegirla de la lista: ahora basta el nombre, sin importar mayúsculas ni tildes. Si falta la comuna, el aviso dice dónde escribirla y lleva el cursor a ese campo.

### Removed

- "Ficha en lenguaje simple" y "Carpeta de resultados" salen del árbol del panel. La ficha y los demás archivos se siguen guardando en la carpeta de resultados.

## [0.2.0] - 2026-12-19

### Added

- Panel lateral de Atalaya: comuna con buscador, árbol por amenaza y ajustes plegados con sus valores por defecto. Cada resultado (zonas, minutos por manzana, puntos de encuentro, límite, ficha, mapa y carpeta) se carga con doble clic o arrastrándolo al mapa o al panel de capas. Si el resultado no existe, se calcula una sola vez por comuna y ajustes, y después se carga solo lo pedido, en su grupo, en orden y sin duplicar.
- Pie del panel: "Atalaya <versión> · Dann LeBeau by Geopolis", con enlaces.

### Changed

- Logo nuevo: monograma en el que la A es el cerro, el travesaño una ola y el punto la vigía.
- El botón de la barra abre y cierra el panel. El autor en la ficha del plugin pasa a ser "Dann LeBeau by Geopolis".

### Removed

- El asistente por pasos, reemplazado por el panel. El cálculo de tsunami no cambia.

## [0.1.1] - 2026-12-19

### Changed

- El plugin pasa a llamarse Atalaya: carpeta y paquete `atalaya`, menú, títulos, ficha, registro y ZIP `atalaya_<versión>.zip`. El repo pasa a `plugin-atalaya`. Lo de Geopolis Consultores (autor, licencia) no cambia.
- La caché pasa a `%LOCALAPPDATA%/atalaya` (variable `ATALAYA_CACHE`) y los ajustes del asistente a la clave `atalaya/`; los de la versión anterior no se migran.

## [0.1.0] - 2026-12-19

### Added

- Plugin de QGIS (3.34 a 4.x) con un asistente por pasos: región y comuna, amenaza, ajustes, cálculo en segundo plano (cancelable) y resultado.
- Tsunami, primera amenaza:
  - **Dónde:** área de evacuación de SENAPRED, inundación de las cartas SHOA (vía BCN) y zona modelada por cota con Copernicus DEM GLO-30. La zona modelada exige conexión con el mar (excluye hondonadas aisladas) y admite un tope de distancia a la costa.
  - **A quién:** personas, mayores de 60, niños de 0 a 5, personas con dificultad para moverse y viviendas del Censo 2024 (INE), con las manzanas partidas repartidas según las huellas de edificios de Microsoft.
  - **Cuánto tiempo:** distancia caminando por calles y senderos de OpenStreetMap hasta salir de la zona, a dos velocidades (1,0 y 0,7 m/s por defecto) y, si se indica, cuántas personas superan los minutos disponibles.
- Resultados por ejecución: GeoPackage con las capas (manzanas recortadas a la parte expuesta), ficha en lenguaje simple (HTML), mapa A4 en PDF y `registro.json` con fuentes, licencias, parámetros y huellas SHA-256.
- Lista de las 345 comunas del INE, con las 97 que tienen área de evacuación de SENAPRED (`scripts/generar_comunas.py`).
- Pruebas sin internet (relieves, manzanas y redes sintéticas; plugin, asistente, capas y PDF en QGIS sin ventana), `Containerfile` con la imagen oficial de QGIS y workflow de CI con QGIS 3.34 y estable.
- `scripts/empaquetar.py` arma el ZIP instalable.

## [0.0.1] - 2026-12-19

### Added

- Archivos base del repo: README, `.gitignore`, checks de changelog y seguridad, Dependabot y etiquetado por versión.
- Plan de la primera entrega (tsunami), con sus decisiones de método.

