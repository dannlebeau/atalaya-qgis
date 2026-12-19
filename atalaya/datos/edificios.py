"""Huellas de edificios de Microsoft (Global ML Building Footprints), por cuadrante (quadkey de nivel 9).

Se usan solo para repartir la población de las manzanas que la zona parte en dos. Son detecciones sobre imágenes
satelitales: faltan edificios en algunos sectores (en el norte de Chile detectan menos que Google) y también
incluyen galpones y bodegas.
"""

import csv
import gzip
import json
import math
import os

from osgeo import ogr

from . import descarga
from ..nucleo import geo

INDICE = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
FUENTE = "Microsoft Global ML Building Footprints"
LICENCIA = "ODbL 1.0 (Microsoft Global ML Building Footprints): citar \"© Microsoft\""
NIVEL = 9


def quadkey(lon, lat, nivel=NIVEL):
    lat = max(min(lat, 85.05112878), -85.05112878)
    x = int((lon + 180.0) / 360.0 * (1 << nivel))
    s = math.sin(math.radians(lat))
    y = int((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * (1 << nivel))
    x = min(max(x, 0), (1 << nivel) - 1)
    y = min(max(y, 0), (1 << nivel) - 1)
    clave = ""
    for i in range(nivel, 0, -1):
        mascara = 1 << (i - 1)
        clave += str((1 if x & mascara else 0) + (2 if y & mascara else 0))
    return clave


def quadkeys(bbox):
    w, s, e, n = bbox
    claves = set()
    pasos = 24
    for i in range(pasos + 1):
        for j in range(pasos + 1):
            claves.add(quadkey(w + (e - w) * i / pasos, s + (n - s) * j / pasos))
    return sorted(claves)


def _indice(cache):
    ruta = descarga.en_cache(INDICE, os.path.join(cache, "edificios", "dataset-links.csv"), dias=90)
    with open(ruta, encoding="utf-8") as f:
        return [fila for fila in csv.DictReader(f) if fila.get("Location") == "Chile"]


def cargar(bbox_wgs84, srs_destino, cache=None):
    """Polígonos (métricos) de los edificios del recuadro y las URL usadas."""
    cache = cache or descarga.carpeta_cache()
    indice = _indice(cache)
    claves = set(quadkeys(bbox_wgs84))
    filas = [f for f in indice if f["QuadKey"] in claves]
    w, s, e, n = bbox_wgs84
    a_destino = geo.transformador(geo.srs_epsg(4326), srs_destino)
    poligonos, urls = [], []
    for fila in filas:
        ruta = descarga.en_cache(fila["Url"], os.path.join(cache, "edificios", fila["QuadKey"] + ".csv.gz"), dias=180)
        urls.append(fila["Url"])
        with gzip.open(ruta, "rt", encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if not linea:
                    continue
                obj = json.loads(linea)
                anillo = obj["geometry"]["coordinates"][0]
                lons = [p[0] for p in anillo]
                lats = [p[1] for p in anillo]
                if max(lons) < w or min(lons) > e or max(lats) < s or min(lats) > n:
                    continue
                g = ogr.CreateGeometryFromJson(json.dumps(obj["geometry"]))
                if g is None:
                    continue
                g.Transform(a_destino)
                poligonos.append(g)
    return poligonos, urls


