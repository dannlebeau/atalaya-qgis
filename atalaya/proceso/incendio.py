"""Proceso completo de incendio forestal para una comuna.

1. Límite comunal, manzanas y entidades del Censo 2024 (INE).
2. Cobertura ESA WorldCover con margen, para que la vegetación que está fuera de la comuna también cuente.
3. Franja de interfaz: la vegetación combustible y el terreno a cierta distancia o menos de ella, por tramos
   (nucleo.incendio).
4. Población dentro de la zona y de cada tramo, repartiendo las manzanas partidas según sus edificios.
5. Distancia y tiempo caminando por calles OSM hasta salir de la zona.
6. GeoPackage, ficha en lenguaje simple y registro de fuentes.

Por ahora no se compara con una zona oficial de interfaz (CONAF, MINVU): la zona es la modelada en todas las
comunas.
"""

import datetime
import math
import os

from osgeo import ogr

from .. import datos, version
from ..datos import censo, descarga, edificios, osm, worldcover
from ..nucleo import ficha, geo, incendio, poblacion, red, registro, tsunami as nucleo_tsunami
from . import salida
from .tsunami import Cancelado, _bbox_wgs84, _escribir_manzanas, _evacuacion

PARAMETROS = dict(incendio.PARAMETROS, velocidades=[1.0, 0.7], minutos_disponibles=None)
MARGEN_M = 3000.0  # cobertura fuera de la comuna: vegetación vecina y salida de la zona por las calles
MAX_CELDAS = 1.6e7  # en comunas muy grandes se baja la resolución para que el cálculo siga tomando minutos

LIMITACIONES = [
    "La zona no simula el avance del fuego: marca la vegetación que puede quemarse y el terreno cercano a ella, "
    "sin considerar el viento, la pendiente ni la humedad.",
    "La vegetación sale de ESA WorldCover 2021, un mapa satelital de 10 m: no distingue plantaciones de bosque "
    "nativo y no refleja lo que cambió después de 2021 (talas, incendios, loteos nuevos).",
    "Los cultivos no cuentan como vegetación combustible, aunque pueden quemarse en verano.",
    "Las manchas de vegetación de menos de 50 ha (con el valor por defecto), como plazas y parques urbanos, no se "
    "cuentan; los claros de menos de esa superficie dentro de la vegetación sí.",
    "La población es la que vive en cada manzana según el Censo 2024, no la que está ahí a la hora del evento.",
    "Las manzanas partidas se reparten según las huellas de edificios de Microsoft, que no detectan todos los "
    "edificios; donde no hay ninguno, se reparte según el área.",
    "El tiempo caminando no incluye congestión, demora en reaccionar, humo ni la pendiente de las calles: en un "
    "incendio la salida puede quedar cortada.",
]


class SinVegetacion(RuntimeError):
    pass


def ejecutar(cut, carpeta, parametros=None, cache=None, avance=None, cancelado=None):
    """Corre el análisis y deja en `carpeta`: incendio.gpkg, ficha.html, registro.json y cobertura.tif."""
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
    reg = registro.Registro(version(), dict(p, amenaza="incendio", cut=cut, comuna=c["comuna"],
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

    # 2 y 3. Cobertura y zona
    paso(12, "Descargando la cobertura de suelo ESA WorldCover de la comuna y sus alrededores")
    minx, maxx, miny, maxy = limite.GetEnvelope()
    area_m2 = (maxx - minx + 2 * MARGEN_M) * (maxy - miny + 2 * MARGEN_M)
    resolucion = max(10.0, math.ceil(math.sqrt(area_m2 / MAX_CELDAS)))
    ruta_cob, mosaicos = worldcover.cobertura(c["bbox"], srs, os.path.join(carpeta, "cobertura.tif"),
                                              margen_m=MARGEN_M, resolucion=resolucion)
    reg.fuente("Cobertura de suelo ({} m)".format(ficha.numero(resolucion)), worldcover.FUENTE,
               ", ".join(mosaicos), worldcover.LICENCIA)
    paso(22, "Midiendo la distancia de cada lugar a la vegetación combustible")
    clases, gt, wkt = worldcover.leer(ruta_cob)
    tramo, info = incendio.zona_modelada(clases, gt, wkt, p)
    lista = info["tramos"]
    zona = geo.valida(nucleo_tsunami.vectorizar(tramo > 0, gt, wkt).Intersection(limite)) if tramo.any() else None
    if zona is None or zona.IsEmpty():
        raise SinVegetacion("{} no tiene vegetación combustible (árboles, matorral o pastizal) en manchas de {} ha o "
                            "más a {} m o menos.".format(ficha.nombre_propio(c["comuna"]),
                                                          ficha.numero(p["parche_ha"]), ficha.numero(p["ancho_m"])))
    geoms_tramo = []
    for i, (desde, hasta) in enumerate(lista, start=1):
        g = nucleo_tsunami.vectorizar(tramo == i, gt, wkt) if (tramo == i).any() else None
        g = geo.valida(g.Intersection(limite)) if g is not None and not g.IsEmpty() else None
        geoms_tramo.append(g)
    veg = info["vegetacion"]
    filas_r, cols_r = veg.shape
    en_comuna = geo.MascaraZona(limite, srs, (gt[0], gt[3] - filas_r * resolucion, gt[0] + cols_r * resolucion, gt[3]),
                                resolucion).matriz[:filas_r, :cols_r]
    celda_ha = resolucion * resolucion / 10000.0
    clases_ha = {worldcover.CLASES[k]: float((veg & (clases == k) & en_comuna).sum() * celda_ha)
                 for k in incendio.COMBUSTIBLES}
    geom_veg = geo.valida(nucleo_tsunami.vectorizar(veg, gt, wkt).Intersection(limite)) if veg.any() else None
    zonas = {"modelada": {
        "geom": zona, "disponible": True, "area_ha": geo.area_ha(zona),
        "detalle": "vegetación combustible y terreno a {} m o menos de ella".format(ficha.numero(p["ancho_m"])),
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
    paso(55, "Calculando la población dentro de la zona y de cada tramo")
    filas, totales = poblacion.exponer(manzanas, zona, indice_edificios)
    zonas["modelada"]["totales"] = totales
    por_zona = {"modelada": filas}
    por_tramo = []
    for (desde, hasta), g in zip(lista, geoms_tramo):
        t = poblacion.exponer(manzanas, g, indice_edificios)[1] if g is not None else None
        por_tramo.append({"nombre": incendio.nombre_tramo(desde, hasta), "desde": desde, "hasta": hasta,
                          "area_ha": geo.area_ha(g), "totales": t})

    # 5. Evacuación: se sale de la zona completa, también la que sigue fuera de la comuna
    evacuacion = None
    nota_evacuacion = ""
    if totales["manzanas_expuestas"]:
        paso(65, "Descargando calles, pasajes y senderos de OpenStreetMap")
        try:
            lineas_osm = osm.a_metrico(osm.calles(_bbox_wgs84(zona, srs, MARGEN_M), cache), srs)
            reg.fuente("Red caminable", osm.FUENTE, "https://overpass-api.de", osm.LICENCIA, cantidad=len(lineas_osm))
            paso(75, "Midiendo la distancia caminando hasta salir de la zona")
            grafo = red.Red(lineas_osm)
            dentro = incendio.MascaraRaster(tramo > 0, gt)
            dist_nodos, _n_salidas = red.distancia_a_salida(grafo, dentro.contiene)
            evacuacion = _evacuacion(manzanas, filas, zona, grafo, dist_nodos, p)
        except descarga.ErrorDescarga as err:
            nota_evacuacion = "OpenStreetMap no respondió ({})".format(err)
            avisos.append("No se pudo calcular el tiempo para salir caminando: " + nota_evacuacion)
    else:
        nota_evacuacion = "nadie vive dentro de la zona según el Censo 2024"

    # 6. Salidas
    paso(88, "Guardando capas, ficha y registro")
    ruta_gpkg = os.path.join(carpeta, "incendio.gpkg")
    if os.path.exists(ruta_gpkg):
        os.remove(ruta_gpkg)
    salida.escribir(ruta_gpkg, "limite_comunal", srs, ogr.wkbMultiPolygon,
                    [(limite, {"cut": cut, "comuna": c["comuna"]})])
    salida.escribir(ruta_gpkg, "zona_incendio", srs, ogr.wkbMultiPolygon,
                    [(g, {"tramo": t["nombre"], "desde_m": t["desde"], "hasta_m": t["hasta"],
                          "area_ha": round(t["area_ha"], 2),
                          "personas": round(t["totales"]["n_per"], 1) if t["totales"] else 0.0})
                     for g, t in zip(geoms_tramo, por_tramo) if g is not None],
                    [("tramo", str), ("desde_m", float), ("hasta_m", float), ("area_ha", float),
                     ("personas", float)])
    if geom_veg is not None and not geom_veg.IsEmpty():
        salida.escribir(ruta_gpkg, "vegetacion_combustible", srs, ogr.wkbMultiPolygon,
                        [(geom_veg, {"area_ha": round(geo.area_ha(geom_veg), 2)})])
    _escribir_manzanas(ruta_gpkg, srs, manzanas, por_zona, "modelada", zona, evacuacion, p)

    resultado = {
        "amenaza": "incendio", "cut": cut, "comuna": ficha.nombre_propio(c["comuna"]),
        "region": ficha.nombre_propio(c["region"]), "version": version(),
        "fecha": datetime.date.today().strftime("%d-%m-%Y"), "parametros": p, "zona_principal": "modelada",
        "zonas": {k: {kk: vv for kk, vv in z.items() if kk != "geom"} for k, z in zonas.items()},
        "tramos": por_tramo, "vegetacion_ha": geo.area_ha(geom_veg),
        "clases_ha": clases_ha, "resolucion_m": resolucion,
        "poblacion_comuna": poblacion_comuna, "avisos": avisos,
        "evacuacion": evacuacion and {k: v for k, v in evacuacion.items() if k != "por_manzana"},
        "evacuacion_nota": nota_evacuacion, "limitaciones": LIMITACIONES, "fuentes": reg.fuentes,
    }
    ruta_ficha = os.path.join(carpeta, "ficha.html")
    with open(ruta_ficha, "w", encoding="utf-8") as f:
        f.write(ficha.generar_incendio(resultado))
    reg.datos["resultado"] = {k: resultado[k] for k in ("zonas", "tramos", "vegetacion_ha", "evacuacion",
                                                         "poblacion_comuna", "avisos")}
    reg.guardar(carpeta, [ruta_gpkg, ruta_ficha, ruta_cob])
    avance(100, "Listo")
    resultado.update({"gpkg": ruta_gpkg, "ficha": ruta_ficha, "carpeta": carpeta})
    return resultado
