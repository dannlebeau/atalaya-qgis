"""Proceso completo de tsunami para una comuna.

1. Límite comunal, manzanas y entidades del Censo 2024 (INE).
2. Zonas: área de evacuación de SENAPRED, inundación de las cartas SHOA y zona modelada por cota (Copernicus).
3. Población dentro de cada zona, repartiendo las manzanas partidas según sus edificios.
4. Distancia y tiempo caminando por calles OSM hasta salir de la zona principal.
5. GeoPackage, ficha en lenguaje simple y registro de fuentes.

La zona principal (la que se usa para el tiempo de evacuación) es el área de evacuación de SENAPRED si existe para
la comuna; si no, la zona modelada.
"""

import datetime
import math
import os

from osgeo import ogr

from .. import datos, version
from ..datos import arcgis, censo, copernicus, descarga, edificios, osm
from ..nucleo import ficha, geo, poblacion, red, registro, tsunami
from . import salida

PARAMETROS = {"cota_m": 30.0, "tope_m": None, "velocidades": [1.0, 0.7], "minutos_disponibles": None}

LIMITACIONES = [
    "La zona modelada no simula la ola: marca el terreno que está bajo la cota y conectado con el mar.",
    "El relieve de Copernicus es de superficie: en la ciudad incluye en parte la altura de edificios y árboles, "
    "así que la zona modelada puede quedar más chica que la real.",
    "La población es la que vive en cada manzana según el Censo 2024, no la que está ahí a la hora del evento "
    "(turistas, trabajadores, estudiantes).",
    "Las manzanas partidas se reparten según las huellas de edificios de Microsoft, que no detectan todos los "
    "edificios; donde no hay ninguno, se reparte según el área.",
    "El tiempo caminando no incluye congestión, demora en reaccionar ni la pendiente de las calles.",
    "SENAPRED indica que el despliegue de su visor es referencial.",
]


class SinCosta(RuntimeError):
    pass


class Cancelado(RuntimeError):
    pass


def _bbox_wgs84(geom, srs_metrico, margen_m=0.0):
    minx, maxx, miny, maxy = geom.GetEnvelope()
    t = geo.transformador(srs_metrico.Clone(), geo.srs_epsg(4326))
    return geo.bbox_reproyectado((minx - margen_m, miny - margen_m, maxx + margen_m, maxy + margen_m), t)


def _union(objetos):
    return geo.multipoligono([g for g, _a in objetos if g.GetDimension() == 2])


def ejecutar(cut, carpeta, parametros=None, cache=None, avance=None, cancelado=None):
    """Corre el análisis y deja en `carpeta`: tsunami.gpkg, ficha.html, registro.json y relieve.tif."""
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
    reg = registro.Registro(version(), dict(p, cut=cut, comuna=c["comuna"], srs=srs.GetAuthorityCode(None)))
    avisos = []

    # 1. Censo
    paso(2, "Descargando la cartografía del Censo 2024 de la región (solo la primera vez)")
    gpkg = censo.gpkg_region(c["cod_region"], cache)
    limite = censo.limite_comuna(gpkg, cut, srs)
    manzanas = censo.manzanas(gpkg, cut, srs)
    poblacion_comuna = sum(m["n_per"] or 0 for m in manzanas)
    reg.fuente("Límite comunal, manzanas y entidades rurales", censo.FUENTE, censo.url_region(c["cod_region"]),
               censo.LICENCIA, cantidad=len(manzanas))

    # 2. Zonas
    zonas = {}
    paso(12, "Consultando el área de evacuación de SENAPRED")
    try:
        obj = arcgis.consultar(arcgis.SENAPRED_EVACUACION, c["bbox"], srs, recorte=limite)
        zona = _union(obj)
        zonas["senapred"] = {"geom": zona, "disponible": not zona.IsEmpty(), "atributos": obj,
                             "detalle": "{} sectores".format(len(obj)) if obj else "SENAPRED no publica área aquí"}
        reg.fuente(arcgis.SENAPRED_EVACUACION["dato"], arcgis.SENAPRED_EVACUACION["fuente"],
                   arcgis.SENAPRED_EVACUACION["url"], arcgis.SENAPRED_EVACUACION["licencia"], cantidad=len(obj))
    except descarga.ErrorDescarga as err:
        zonas["senapred"] = {"disponible": False, "detalle": "el servicio no respondió"}
        avisos.append("El servicio de SENAPRED no respondió: {}".format(err))

    paso(18, "Consultando las cartas de inundación del SHOA")
    try:
        obj = arcgis.consultar(arcgis.SHOA_INUNDACION, c["bbox"], srs, recorte=limite)
        zona = _union(obj)
        cartas = sorted({parte.strip() for _g, a in obj for parte in str(a.get("nom_kmz") or "").split("/")} - {""})
        zonas["shoa"] = {"geom": zona, "disponible": not zona.IsEmpty(), "atributos": obj,
                         "detalle": ("cartas: " + ", ".join(cartas)) if cartas else "sin carta SHOA para la comuna"}
        reg.fuente(arcgis.SHOA_INUNDACION["dato"], arcgis.SHOA_INUNDACION["fuente"], arcgis.SHOA_INUNDACION["url"],
                   arcgis.SHOA_INUNDACION["licencia"], cantidad=len(obj))
    except descarga.ErrorDescarga as err:
        zonas["shoa"] = {"disponible": False, "detalle": "el servicio no respondió"}
        avisos.append("El servicio del SHOA (BCN) no respondió: {}".format(err))

    paso(25, "Descargando el relieve Copernicus y modelando la zona bajo la cota")
    ruta_dem, teselas = copernicus.dem(c["bbox"], srs, os.path.join(carpeta, "relieve.tif"))
    elev, gt, wkt, nodata = copernicus.leer(ruta_dem)
    mascara, info = tsunami.zona_modelada(elev, gt, wkt, cota=p["cota_m"], tope_m=p["tope_m"], nodata=nodata)
    reg.fuente("Relieve (30 m)", copernicus.FUENTE, ", ".join(teselas), copernicus.LICENCIA)
    if info["hay_mar"] and mascara.any():
        zona = geo.valida(tsunami.vectorizar(mascara, gt, wkt).Intersection(limite))
        zonas["modelada"] = {"geom": zona, "disponible": not zona.IsEmpty(),
                             "detalle": "terreno a {} m o menos, conectado con el mar{}".format(
                                 ficha.numero(p["cota_m"]),
                                 ", hasta {} m de la costa".format(ficha.numero(p["tope_m"])) if p["tope_m"] else "")}
    else:
        zonas["modelada"] = {"disponible": False, "detalle": "la comuna no toca el mar en el relieve"}

    if zonas["senapred"].get("disponible"):
        principal = "senapred"
    elif zonas["modelada"].get("disponible"):
        principal = "modelada"
    else:
        raise SinCosta("{} no tiene área de evacuación de SENAPRED ni terreno bajo {} m conectado con el mar."
                       .format(ficha.nombre_propio(c["comuna"]), ficha.numero(p["cota_m"])))
    if principal == "modelada":
        avisos.append("SENAPRED no publica área de evacuación para esta comuna: se usa la zona modelada.")

    for z in zonas.values():
        if z.get("disponible"):
            z["area_ha"] = geo.area_ha(z["geom"])

    comparacion = None
    referencia = "shoa" if zonas["shoa"].get("disponible") else ("senapred" if principal == "senapred" else None)
    if referencia and zonas["modelada"].get("disponible"):
        comparacion = tsunami.comparar(zonas["modelada"]["geom"], zonas[referencia]["geom"])
        if comparacion:
            comparacion["referencia"] = referencia

    # 3. Población
    paso(40, "Descargando huellas de edificios para repartir las manzanas partidas")
    disponibles = [k for k in ("senapred", "shoa", "modelada") if zonas[k].get("disponible")]
    alcance = geo.multipoligono([zonas[k]["geom"] for k in disponibles])
    indice_edificios = poblacion.Edificios()
    try:
        huellas, urls = edificios.cargar(_bbox_wgs84(alcance, srs, 300), srs, cache)
        for h in huellas:
            indice_edificios.agregar(h)
        reg.fuente("Huellas de edificios", edificios.FUENTE, ", ".join(urls) or edificios.INDICE,
                   edificios.LICENCIA, cantidad=len(huellas))
    except descarga.ErrorDescarga as err:
        avisos.append("No se pudieron descargar los edificios ({}): las manzanas partidas se reparten por área."
                      .format(err))

    paso(55, "Calculando la población dentro de cada zona")
    por_zona = {}
    for k in disponibles:
        filas, totales = poblacion.exponer(manzanas, zonas[k]["geom"], indice_edificios)
        zonas[k]["totales"] = totales
        por_zona[k] = filas

    # 4. Evacuación
    evacuacion = None
    nota_evacuacion = ""
    paso(65, "Descargando calles, pasajes y senderos de OpenStreetMap")
    try:
        zona_p = zonas[principal]["geom"]
        bbox_red = _bbox_wgs84(zona_p, srs, 3000)
        lineas = osm.a_metrico(osm.calles(bbox_red, cache), srs)
        reg.fuente("Red caminable", osm.FUENTE, "https://overpass-api.de", osm.LICENCIA, cantidad=len(lineas))
        paso(75, "Midiendo la distancia caminando hasta salir de la zona")
        grafo = red.Red(lineas)
        minx, maxx, miny, maxy = zona_p.GetEnvelope()
        extension = (minx - 3000, miny - 3000, maxx + 3000, maxy + 3000)
        res = max(5.0, math.sqrt((extension[2] - extension[0]) * (extension[3] - extension[1]) / 2.0e7))
        dentro = geo.MascaraZona(zona_p, srs, extension, res)
        dist_nodos, n_salidas = red.distancia_a_salida(grafo, dentro.contiene)
        evacuacion = _evacuacion(manzanas, por_zona[principal], zona_p, grafo, dist_nodos, p)
    except descarga.ErrorDescarga as err:
        nota_evacuacion = "OpenStreetMap no respondió ({})".format(err)
        avisos.append("No se pudo calcular el tiempo de evacuación: " + nota_evacuacion)

    # 5. Salidas
    paso(88, "Guardando capas, ficha y registro")
    ruta_gpkg = os.path.join(carpeta, "tsunami.gpkg")
    if os.path.exists(ruta_gpkg):
        os.remove(ruta_gpkg)
    salida.escribir(ruta_gpkg, "limite_comunal", srs, ogr.wkbMultiPolygon,
                    [(limite, {"cut": cut, "comuna": c["comuna"]})])
    for k, nombre in (("senapred", "area_evacuacion_senapred"), ("shoa", "inundacion_shoa"),
                      ("modelada", "zona_modelada")):
        z = zonas[k]
        if not z.get("disponible"):
            continue
        if z.get("atributos"):
            filas = [(g, {a: v for a, v in attrs.items() if not a.lower().startswith("shape")})
                     for g, attrs in z["atributos"] if g.GetDimension() == 2]
        else:
            filas = [(z["geom"], {"cota_m": p["cota_m"], "area_ha": round(z["area_ha"], 2)})]
        salida.escribir(ruta_gpkg, nombre, srs, ogr.wkbMultiPolygon, filas)
    try:
        puntos = arcgis.consultar(arcgis.SENAPRED_PUNTOS, _bbox_wgs84(limite, srs, 2000), srs)
        if puntos:
            salida.escribir(ruta_gpkg, "puntos_encuentro_senapred", srs, ogr.wkbPoint, puntos)
            reg.fuente(arcgis.SENAPRED_PUNTOS["dato"], arcgis.SENAPRED_PUNTOS["fuente"], arcgis.SENAPRED_PUNTOS["url"],
                       arcgis.SENAPRED_PUNTOS["licencia"], cantidad=len(puntos))
    except descarga.ErrorDescarga as err:
        avisos.append("No se pudieron leer los puntos de encuentro de SENAPRED: {}".format(err))
    _escribir_manzanas(ruta_gpkg, srs, manzanas, por_zona, principal, zonas[principal]["geom"], evacuacion, p)

    resultado = {
        "cut": cut, "comuna": ficha.nombre_propio(c["comuna"]), "region": ficha.nombre_propio(c["region"]), "version": version(),
        "fecha": datetime.date.today().strftime("%d-%m-%Y"), "parametros": p, "zona_principal": principal,
        "zonas": {k: {kk: vv for kk, vv in z.items() if kk not in ("geom", "atributos")} for k, z in zonas.items()},
        "comparacion": comparacion, "poblacion_comuna": poblacion_comuna, "avisos": avisos,
        "evacuacion": evacuacion and {k: v for k, v in evacuacion.items() if k != "por_manzana"},
        "evacuacion_nota": nota_evacuacion, "limitaciones": LIMITACIONES, "fuentes": reg.fuentes,
    }
    ruta_ficha = os.path.join(carpeta, "ficha.html")
    with open(ruta_ficha, "w", encoding="utf-8") as f:
        f.write(ficha.generar(resultado))
    reg.datos["resultado"] = {k: resultado[k] for k in ("zona_principal", "zonas", "comparacion", "evacuacion",
                                                         "poblacion_comuna", "avisos")}
    reg.guardar(carpeta, [ruta_gpkg, ruta_ficha, ruta_dem])
    avance(100, "Listo")
    resultado.update({"gpkg": ruta_gpkg, "ficha": ruta_ficha, "carpeta": carpeta})
    return resultado


def _evacuacion(manzanas, filas_principal, zona, grafo, dist_nodos, p):
    velocidades = p["velocidades"]
    bandas = {str(v): {} for v in velocidades}
    sobre = {str(v): 0.0 for v in velocidades}
    sin_ruta = 0.0
    por_manzana = {}
    for i, (m, fila) in enumerate(zip(manzanas, filas_principal)):
        if fila["fraccion"] <= 0:
            continue
        personas = fila["exp_n_per"] or 0.0
        parte = m["geom"] if fila["metodo"] == "dentro" else m["geom"].Intersection(zona)
        if parte is None or parte.IsEmpty():
            parte = m["geom"]
        punto = parte.PointOnSurface()
        nodo, d_snap = grafo.cercano(punto.GetX(), punto.GetY())
        if nodo is None or math.isinf(dist_nodos[nodo]):
            sin_ruta += personas
            por_manzana[i] = None
            continue
        distancia = d_snap + dist_nodos[nodo]
        por_manzana[i] = distancia
        for v in velocidades:
            minutos = red.minutos(distancia, v)
            clave = ficha.nombre_banda(ficha.banda(minutos))
            bandas[str(v)][clave] = bandas[str(v)].get(clave, 0.0) + personas
            if p.get("minutos_disponibles") and minutos > p["minutos_disponibles"]:
                sobre[str(v)] += personas
    return {"bandas": bandas, "sobre_limite": sobre, "sin_ruta_personas": sin_ruta, "por_manzana": por_manzana}


def _escribir_manzanas(ruta, srs, manzanas, por_zona, principal, zona, evacuacion, p):
    """Solo la parte de cada manzana que queda dentro de la zona principal, con sus cifras."""
    filas = []
    for i, m in enumerate(manzanas):
        fp = por_zona[principal][i]
        if fp["fraccion"] <= 0:
            continue
        a = {"manzent": m["manzent"], "tipo": m["tipo"], "localidad": m["localidad"], "entidad": m["entidad"]}
        for v in poblacion.VARIABLES:
            a[v] = m[v]
        a["fraccion"] = round(fp["fraccion"], 4)
        a["metodo"] = fp["metodo"]
        for v in poblacion.VARIABLES:
            a["exp_" + v] = None if fp["exp_" + v] is None else round(fp["exp_" + v], 2)
        for k, filas_k in por_zona.items():
            if k != principal:
                a["fraccion_" + k] = round(filas_k[i]["fraccion"], 4)
        if evacuacion is not None:
            d = evacuacion["por_manzana"].get(i)
            a["distancia_m"] = None if d is None else round(d, 1)
            for v in p["velocidades"]:
                campo = "minutos_{}".format(str(v).replace(".", "_"))
                a[campo] = None if d is None else round(red.minutos(d, v), 1)
        a["area_total_ha"] = round(m["geom"].GetArea() / 10000.0, 3)
        parte = m["geom"] if fp["metodo"] == "dentro" else geo.valida(m["geom"].Intersection(zona))
        filas.append((parte if parte is not None and not parte.IsEmpty() else m["geom"], a))
    campos = [("manzent", str), ("tipo", str), ("localidad", str), ("entidad", str)]
    campos += [(v, float) for v in poblacion.VARIABLES] + [("fraccion", float), ("metodo", str),
                                                           ("area_total_ha", float)]
    campos += [("exp_" + v, float) for v in poblacion.VARIABLES]
    campos += [("fraccion_" + k, float) for k in por_zona if k != principal]
    if evacuacion is not None:
        campos += [("distancia_m", float)] + [("minutos_{}".format(str(v).replace(".", "_")), float)
                                               for v in p["velocidades"]]
    salida.escribir(ruta, "manzanas_expuestas", srs, ogr.wkbMultiPolygon, filas, campos)

