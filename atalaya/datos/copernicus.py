"""Relieve Copernicus DEM GLO-30 (ESA, 30 m) desde sus COG públicos en AWS.

Es un modelo de superficie: en zonas urbanas incluye en parte la altura de los edificios y la vegetación. El
océano viene aplanado a 0 m y las teselas que son solo mar no existen (quedan sin dato = mar).
"""

import math
import os

from osgeo import gdal

from ..nucleo import geo

BASE = "https://copernicus-dem-30m.s3.amazonaws.com"
FUENTE = "Copernicus DEM GLO-30 (ESA), vía AWS Open Data"
LICENCIA = "Licencia Copernicus DEM (uso libre, también comercial): citar \"© DLR e.V. 2010-2014 y © Airbus " \
           "Defence and Space GmbH 2014-2018, provisto bajo COPERNICUS por la Unión Europea y la ESA\""
SIN_DATO = -9999.0


def nombre_tesela(lat, lon):
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return "Copernicus_DSM_COG_10_{}{:02d}_00_{}{:03d}_00_DEM".format(ns, abs(lat), ew, abs(lon))


def teselas(bbox):
    w, s, e, n = bbox
    for lat in range(int(math.floor(s)), int(math.floor(n)) + 1):
        for lon in range(int(math.floor(w)), int(math.floor(e)) + 1):
            nombre = nombre_tesela(lat, lon)
            yield "{}/{}/{}.tif".format(BASE, nombre, nombre)


def dem(bbox_wgs84, srs_destino, destino, margen_m=2000.0, resolucion=30.0):
    """Recorta y reproyecta el DEM al recuadro (con margen) y lo guarda en `destino` (GeoTIFF)."""
    gdal.SetConfigOption("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    disponibles = []
    for url in teselas(bbox_wgs84):
        try:
            if gdal.Open("/vsicurl/" + url) is not None:
                disponibles.append("/vsicurl/" + url)
        except RuntimeError:
            continue  # tesela de solo mar: no existe
    if not disponibles:
        raise RuntimeError("Copernicus no tiene relieve para esta zona")
    a_destino = geo.transformador(geo.srs_epsg(4326), srs_destino)
    minx, miny, maxx, maxy = geo.bbox_reproyectado(bbox_wgs84, a_destino, margen_m)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    vrt = gdal.BuildVRT("", disponibles)
    gdal.Warp(destino, vrt, dstSRS=srs_destino.ExportToWkt(), outputBounds=(minx, miny, maxx, maxy),
              xRes=resolucion, yRes=resolucion, resampleAlg="bilinear", dstNodata=SIN_DATO,
              creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
    return destino, [u.replace("/vsicurl/", "") for u in disponibles]


def leer(ruta):
    ds = gdal.Open(ruta)
    banda = ds.GetRasterBand(1)
    return banda.ReadAsArray().astype("float64"), ds.GetGeoTransform(), ds.GetProjection(), banda.GetNoDataValue()
