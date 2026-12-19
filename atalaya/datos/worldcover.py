"""Cobertura de suelo ESA WorldCover 2021 (10 m) desde sus COG públicos en AWS.

Viene en mosaicos de 3° × 3°, nombrados por su esquina suroeste (p. ej. S36W072 cubre de 36° S a 33° S y de 72° O
a 69° O). Las clases están en `CLASES`; los mosaicos que son solo mar no existen.
"""

import math
import os

from osgeo import gdal

from ..nucleo import geo

BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map"
FUENTE = "ESA WorldCover 10 m 2021 v200 (ESA), vía AWS Open Data"
LICENCIA = "CC BY 4.0: citar \"© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) " \
           "processed by ESA WorldCover consortium\""
SIN_DATO = 0
CLASES = {
    10: "árboles", 20: "matorral", 30: "pastizal", 40: "cultivos", 50: "construido", 60: "suelo desnudo",
    70: "nieve y hielo", 80: "agua", 90: "humedal herbáceo", 95: "manglar", 100: "musgo y liquen",
}


def nombre_mosaico(lat, lon):
    """Mosaico de 3° que contiene la esquina (lat, lon) redondeada hacia el suroeste."""
    lat3 = int(math.floor(lat / 3.0)) * 3
    lon3 = int(math.floor(lon / 3.0)) * 3
    return "ESA_WorldCover_10m_2021_v200_{}{:02d}{}{:03d}_Map".format(
        "N" if lat3 >= 0 else "S", abs(lat3), "E" if lon3 >= 0 else "W", abs(lon3))


def mosaicos(bbox):
    w, s, e, n = bbox
    nombres = []
    for lat in range(int(math.floor(s / 3.0)) * 3, int(math.floor(n / 3.0)) * 3 + 1, 3):
        for lon in range(int(math.floor(w / 3.0)) * 3, int(math.floor(e / 3.0)) * 3 + 1, 3):
            nombre = nombre_mosaico(lat, lon)
            if nombre not in nombres:
                nombres.append(nombre)
    return ["{}/{}.tif".format(BASE, nombre) for nombre in nombres]


def cobertura(bbox_wgs84, srs_destino, destino, margen_m=0.0, resolucion=10.0):
    """Recorta y reproyecta la cobertura al recuadro (con margen) y la guarda en `destino` (GeoTIFF).

    Se remuestrea por moda: cada celda toma la clase más frecuente, no un promedio sin sentido entre clases.
    """
    gdal.SetConfigOption("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    disponibles = []
    for url in mosaicos(bbox_wgs84):
        try:
            if gdal.Open("/vsicurl/" + url) is not None:
                disponibles.append("/vsicurl/" + url)
        except RuntimeError:
            continue  # mosaico de solo mar: no existe
    if not disponibles:
        raise RuntimeError("WorldCover no tiene cobertura para esta zona")
    a_destino = geo.transformador(geo.srs_epsg(4326), srs_destino)
    minx, miny, maxx, maxy = geo.bbox_reproyectado(bbox_wgs84, a_destino, margen_m)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    vrt = gdal.BuildVRT("", disponibles)
    gdal.Warp(destino, vrt, dstSRS=srs_destino.ExportToWkt(), outputBounds=(minx, miny, maxx, maxy),
              xRes=resolucion, yRes=resolucion, resampleAlg="mode" if resolucion > 10.0 else "near",
              dstNodata=SIN_DATO, creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
    return destino, [u.replace("/vsicurl/", "") for u in disponibles]


def leer(ruta):
    ds = gdal.Open(ruta)
    return ds.GetRasterBand(1).ReadAsArray(), ds.GetGeoTransform(), ds.GetProjection()
