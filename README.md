# Atalaya _(atalaya-qgis)_

Plugin QGIS de Geopolis: amenazas naturales y población expuesta en Chile, explicado en simple.

Responde tres preguntas sobre una comuna: dónde puede pasar, a quién le llega y cuánto se demora en salir caminando. Las amenazas son tsunami, aluvión e incendio forestal, y multiamenaza las superpone. Los cambios de cada versión están en [`CHANGELOG.md`](CHANGELOG.md).

## Instalación

### Dependencias

- QGIS 3.34 o superior (probado en 3.44). No necesita nada más: usa lo que trae QGIS (GDAL y numpy).
- Conexión a internet al calcular: los datos se descargan para la comuna elegida y quedan en caché.

```text
QGIS → Complementos → Administrar e instalar complementos → buscar "Atalaya" → Instalar
(activar "Mostrar complementos experimentales" en Configuración si no aparece)
```

## Uso

```text
Botón Atalaya → escribir la comuna → doble clic en Tsunami, Aluvión, Incendio forestal o Multiamenaza (o arrastrar al mapa cualquiera de sus capas)
```

El panel lateral muestra un árbol por amenaza. Cada elemento (zonas, minutos por manzana, puntos de encuentro, límite o mapa para imprimir) se carga con doble clic o arrastrándolo al mapa o al panel de capas. Si todavía no hay resultado para esa comuna y esos ajustes, primero se calcula (una sola vez) y después se carga solo lo pedido, en un grupo propio. En la carpeta de resultados (por defecto `Documentos/Atalaya/`) quedan:

| Archivo | Qué es |
|---|---|
| `ficha.html` | Las tres respuestas en lenguaje simple, con parámetros, fuentes y limitaciones |
| `mapa.pdf` | Mapa A4 con la zona, los minutos por manzana, leyenda, escala y fuentes |
| `tsunami.gpkg`, `aluvion.gpkg`, `incendio.gpkg` o `multiamenaza.gpkg` | Capas con las zonas y las manzanas expuestas con sus cifras |
| `registro.json` | Fuentes, fechas, licencias, parámetros y huella SHA-256 de cada archivo |

## Método

- **Tsunami:** el área de evacuación de SENAPRED donde existe; si no, el terreno a la cota o menos (30 m por defecto) conectado con el mar. Las cartas SHOA se muestran para comparar.
- **Aluvión:** quebradas trazadas con el relieve Copernicus (cuenca de 0,1 km² o más, índice de Melton de 0,3 o más y pendiente de 2° o más) y el terreno entre 5 m bajo y 5 m sobre ellas, hasta 300 m.
- **Incendio forestal:** la vegetación combustible de ESA WorldCover 2021 (árboles, matorral y pastizal, en manchas de 50 ha o más) y el terreno a 400 m o menos de ella, en tramos de 0 a 30, de 30 a 100 y de 100 a 400 m.
- **Multiamenaza:** cuántas y cuáles de las tres alcanzan cada lugar, sin pesos.
- **Población:** manzanas y entidades rurales del Censo 2024; una manzana partida se reparte según la superficie de sus edificios (Microsoft).
- **Tiempo:** distancia por la red caminable de OpenStreetMap hasta salir de la zona, dividida por la velocidad de marcha. No incluye congestión, demora en reaccionar ni pendiente.

| Dato | Fuente | Licencia |
|---|---|---|
| Límite comunal, manzanas y entidades | INE, Censo 2024 | CC BY-SA 4.0 |
| Área de evacuación y puntos de encuentro | SENAPRED, Visor Chile Preparado 2024 | Pública |
| Inundación por tsunami | SHOA (CITSU), vía BCN | Pública |
| Relieve 30 m | Copernicus DEM GLO-30 | Licencia Copernicus DEM |
| Cobertura de suelo 10 m | ESA WorldCover 2021 v200 | CC BY 4.0 |
| Edificios | Microsoft Global ML Building Footprints | ODbL |
| Red caminable | OpenStreetMap vía Overpass | ODbL |

Es una herramienta de análisis preliminar: no reemplaza las cartas del SHOA, los planes de SENAPRED, los planes de protección de CONAF, los estudios de riesgo de los planes reguladores ni las instrucciones de la autoridad.

## Cómo citar

En formato APA 7, con la versión que usaste (el panel la muestra bajo el pie, con un enlace para copiarla):

```text
LeBeau, D. (2026). Atalaya (Versión 0.7.2) [Complemento de QGIS]. Geopolis. https://www.geopolis.cl
```

## Contribuir

Este repositorio es la copia pública de cada versión publicada; el desarrollo se hace en un repositorio interno, así que aquí no se aceptan pull requests. Los errores y las sugerencias van en los [issues](https://github.com/dannlebeau/atalaya-qgis/issues).

## Licencia

`GPL-2.0-or-later` © Geopolis Consultores. El texto está en [`LICENSE`](LICENSE).
