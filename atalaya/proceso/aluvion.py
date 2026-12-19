"""Proceso completo de aluvión para una comuna.

1. Límite comunal, manzanas y entidades del Censo 2024 (INE).
2. Relieve Copernicus con margen, para que las cuencas que nacen fuera de la comuna cuenten entera su área.
3. Quebradas aluvionales y zona por altura sobre la quebrada (nucleo.aluvion).
4. Población dentro de la zona, repartiendo las manzanas partidas según sus edificios.
5. Distancia y tiempo caminando por calles OSM hasta salir de la zona.
6. GeoPackage, ficha en lenguaje simple y registro de fuentes.

No hay una fuente oficial de zonas de aluvión a nivel país (revisado el 2026-12-19): la zona es la modelada en
todas las comunas.
"""

import datetime
import math
import os

from osgeo import ogr

from .. import datos, version
from ..datos import censo, copernicus, descarga, edificios, osm
from ..nucleo import aluvion, ficha, geo, poblacion, red, registro, tsunami as nucleo_tsunami
from . import salida
from .tsunami import Cancelado, _bbox_wgs84, _escribir_manzanas, _evacuacion

PARAMETROS = dict(aluvion.PARAMETROS, velocidades=[1.0, 0.7], minutos_disponibles=None)
MARGEN_M = 5000.0  # relieve fuera de la comuna, para las cuencas que nacen afuera
MAX_CELDAS = 4.0e6  # en comunas muy grandes se baja la resolución para que el cálculo siga tomando minutos

LIMITACIONES = [
    "La zona modelada no simula el flujo del aluvión: marca el fondo de las quebradas que por su cuenca y su "
    "pendiente pueden generar aluviones, y el terreno a pocos metros sobre ellas.",
    "Las quebradas salen del relieve de Copernicus (30 m), que es de superficie: en la ciudad incluye en parte la "
    "altura de edificios y árboles, y las quebradas canalizadas o entubadas pueden no seguir su cauce real.",
    "La altura se mide contra la quebrada más cercana en línea recta, hasta 300 m de ella, y cuenta el terreno "
    "entre 5 m bajo y 5 m sobre ella (con el valor por defecto). La quebrada termina donde la pendiente del cauce baja "
    "de 2°: un aluvión grande puede llegar más lejos.",
    "Los umbrales (cuenca, índice de Melton y altura sobre la quebrada) son criterios generales, no un estudio de "
    "cada quebrada. No hay una fuente oficial de zonas de aluvión a nivel país para comparar.",
    "La población es la que vive en cada manzana según el Censo 2024, no la que está ahí a la hora del evento.",
    "Las manzanas partidas se reparten según las huellas de edificios de Microsoft, que no detectan todos los "
    "edificios; donde no hay ninguno, se reparte según el área.",
    "El tiempo caminando no incluye congestión, demora en reaccionar ni la pendiente de las calles.",
]


class SinQuebradas(RuntimeError):
    pass


def ejecutar(cut, carpeta, parametros=None, cache=None, avance=None, cancelado=None):
    """Corre el análisis y deja en `carpeta`: aluvion.gpkg, ficha.html, registro.json y relieve.tif."""
    p = dict(PARAMETROS)
    p.update(parametros or {})
    avance = avance or (lambda pct, texto: None)
    cancelado = cancelado or (lambda: False)
    cache = cache or descarga.carpeta_cache()
    os.makedirs(carpeta, exist_ok=True)

    def paso(pct, texto):
        if cancelado():
            raise Cancelado("Cancelado por el usuario")
        reg.evento(texto)
        avance(pct, texto)

    c = datos.comuna(cut)
    w, s, e, n = c["bbox"]
    srs = geo.srs_epsg(geo.epsg_utm((w + e) / 2, (s + n) / 2))
    reg = registro.Registro(version(), dict(p, amenaza="aluvion", cut=cut, comuna=c["comuna"],
                                            srs=srs.GetAuthorityCode(None)))
    avisos = []

    # 1. Censo
    paso(2, "Descargando la cartografía del Censo 2024 de la región (solo la primera vez)")
    gpkg = censo.gpkg_region(c["cod_region"], cache)
    limite = censo.limite_comuna(gpkg, cut, srs)
    manzanas = censo.manzanas(gpkg, cut, srs)
    poblacion_comuna = sum(m["n_per"] or 0 for m in manzanas)
    reg.fuente("Límite comunal, manzanas y entidades rurales", censo.FUENTE, censo.url_region(c["cod_region"]),
               censo.LICENCIA, cantidad=len(manzanas))

    # 2 y 3. Relieve y zona
    paso(12, "Descargando el relieve Copernicus de la comuna y sus cuencas")
    minx, maxx, miny, maxy = limite.GetEnvelope()
    area_m2 = (maxx - minx + 2 * MARGEN_M) * (maxy - miny + 2 * MARGEN_M)
    resolucion = max(30.0, math.ceil(math.sqrt(area_m2 / MAX_CELDAS)))
    grados_lat = MARGEN_M / 111320.0
    grados_lon = MARGEN_M / (111320.0 * math.cos(math.radians((s + n) / 2)))
    bbox_cuencas = (w - grados_lon, s - grados_lat, e + grados_lon, n + grados_lat)
    ruta_dem, teselas = copernicus.dem(bbox_cuencas, srs, os.path.join(carpeta, "relieve.tif"), margen_m=0.0,
                                       resolucion=resolucion)
    reg.fuente("Relieve ({} m)".format(ficha.numero(resolucion)), copernicus.FUENTE, ", ".join(teselas),
               copernicus.LICENCIA)
    paso(22, "Trazando las quebradas y midiendo la altura del terreno sobre ellas")
    elev, gt, wkt, nodata = copernicus.leer(ruta_dem)
    mascara, activa, info = aluvion.zona_modelada(elev, gt, nodata=nodata, parametros=p)
    zona = geo.valida(nucleo_tsunami.vectorizar(mascara, gt, wkt).Intersection(limite)) if mascara.any() else None
    if zona is None or zona.IsEmpty():
        nombre = ficha.nombre_propio(c["comuna"])
        raise SinQuebradas("{} no tiene quebradas aluvionales con estos umbrales (cuenca de {} km² o más e índice de "
                           "Melton de {} o más).".format(nombre, ficha.numero(p["cuenca_km2"], 2),
                                                         ficha.numero(p["melton"], 1)))
    lineas = []
    for coords, atributos in aluvion.lineas_quebradas(info, gt, mascara.shape):
        linea = ogr.Geometry(ogr.wkbLineString)
        for x, y in coords:
            linea.AddPoint_2D(x, y)
        recorte = linea.Intersection(limite)
        if recorte is not None and not recorte.IsEmpty() and recorte.GetDimension() == 1:
            lineas.append((ogr.ForceToMultiLineString(recorte), atributos))
    zonas = {"modelada": {
        "geom": zona, "disponible": True, "area_ha": geo.area_ha(zona),
        "detalle": "terreno a {} m o menos sobre {} km de quebradas aluvionales".format(
            ficha.numero(p["hand_m"]), ficha.numero(sum(g.Length() for g, _a in lineas) / 1000.0, 1)),
    }}

    # 4. Población
    paso(40, "Descargando huellas de edificios para repartir las manzanas partidas")
    indice_edificios = poblacion.Edificios()
    try:
        huellas, urls = edificios.cargar(_bbox_wgs84(zona, srs, 300), srs, cache)
        for h in huellas:
            indice_edificios.agregar(h)
        reg.fuente("Huellas de edificios", edificios.FUENTE, ", ".join(urls) or edificios.INDICE,
                   edificios.LICENCIA, cantidad=len(huellas))
    except descarga.ErrorDescarga as err:
        avisos.append("No se pudieron descargar los edificios ({}): las manzanas partidas se reparten por área."
                      .format(err))
    paso(55, "Calculando la población dentro de la zona")
    filas, totales = poblacion.exponer(manzanas, zona, indice_edificios)
    zonas["modelada"]["totales"] = totales
    por_zona = {"modelada": filas}

    # 5. Evacuación
    evacuacion = None
    nota_evacuacion = ""
    if totales["manzanas_expuestas"]:
        paso(65, "Descargando calles, pasajes y senderos de OpenStreetMap")
        try:
            lineas_osm = osm.a_metrico(osm.calles(_bbox_wgs84(zona, srs, 3000), cache), srs)
            reg.fuente("Red caminable", osm.FUENTE, "https://overpass-api.de", osm.LICENCIA, cantidad=len(lineas_osm))
            paso(75, "Midiendo la distancia caminando hasta salir de la zona")
            grafo = red.Red(lineas_osm)
            zx0, zx1, zy0, zy1 = zona.GetEnvelope()
            extension = (zx0 - 3000, zy0 - 3000, zx1 + 3000, zy1 + 3000)
            res = max(5.0, math.sqrt((extension[2] - extension[0]) * (extension[3] - extension[1]) / 2.0e7))
            dentro = geo.MascaraZona(zona, srs, extension, res)
            dist_nodos, _n_salidas = red.distancia_a_salida(grafo, dentro.contiene)
            evacuacion = _evacuacion(manzanas, filas, zona, grafo, dist_nodos, p)
        except descarga.ErrorDescarga as err:
            nota_evacuacion = "OpenStreetMap no respondió ({})".format(err)
            avisos.append("No se pudo calcular el tiempo para salir caminando: " + nota_evacuacion)
    else:
        nota_evacuacion = "nadie vive dentro de la zona según el Censo 2024"

    # 6. Salidas
    paso(88, "Guardando capas, ficha y registro")
    ruta_gpkg = os.path.join(carpeta, "aluvion.gpkg")
    if os.path.exists(ruta_gpkg):
        os.remove(ruta_gpkg)
    salida.escribir(ruta_gpkg, "limite_comunal", srs, ogr.wkbMultiPolygon,
                    [(limite, {"cut": cut, "comuna": c["comuna"]})])
    salida.escribir(ruta_gpkg, "zona_aluvion", srs, ogr.wkbMultiPolygon,
                    [(zona, {"hand_m": p["hand_m"], "area_ha": round(zonas["modelada"]["area_ha"], 2)})])
    if lineas:
        salida.escribir(ruta_gpkg, "quebradas_aluvion", srs, ogr.wkbMultiLineString, lineas,
                        [("cuenca_km2", float), ("melton", float)])
    _escribir_manzanas(ruta_gpkg, srs, manzanas, por_zona, "modelada", zona, evacuacion, p)

    resultado = {
        "amenaza": "aluvion", "cut": cut, "comuna": ficha.nombre_propio(c["comuna"]),
        "region": ficha.nombre_propio(c["region"]), "version": version(),
        "fecha": datetime.date.today().strftime("%d-%m-%Y"), "parametros": p, "zona_principal": "modelada",
        "zonas": {k: {kk: vv for kk, vv in z.items() if kk != "geom"} for k, z in zonas.items()},
        "quebradas": len(lineas), "resolucion_m": resolucion, "poblacion_comuna": poblacion_comuna,
        "avisos": avisos, "evacuacion": evacuacion and {k: v for k, v in evacuacion.items() if k != "por_manzana"},
        "evacuacion_nota": nota_evacuacion, "limitaciones": LIMITACIONES, "fuentes": reg.fuentes,
    }
    ruta_ficha = os.path.join(carpeta, "ficha.html")
    with open(ruta_ficha, "w", encoding="utf-8") as f:
        f.write(ficha.generar_aluvion(resultado))
    reg.datos["resultado"] = {k: resultado[k] for k in ("zonas", "quebradas", "evacuacion", "poblacion_comuna",
                                                         "avisos")}
    reg.guardar(carpeta, [ruta_gpkg, ruta_ficha, ruta_dem])
    avance(100, "Listo")
    resultado.update({"gpkg": ruta_gpkg, "ficha": ruta_ficha, "carpeta": carpeta})
    return resultado
