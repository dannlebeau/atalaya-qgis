"""Franja de interfaz para incendio forestal: el terreno a cierta distancia o menos de vegetación combustible.

Método:

1. Vegetación combustible: las clases árboles, matorral y pastizal de ESA WorldCover 2021 (10 m). Los cultivos no
   cuentan. Las manchas de menos de `parche_ha` (una plaza, un parque urbano regado, un sitio eriazo) se quitan con
   un filtro de tamaño, y los claros de menos de esa superficie dentro de la vegetación quedan como vegetación.
2. Distancia en línea recta de cada celda a la vegetación combustible, hasta `ancho_m`.
3. Zona: la vegetación y el terreno a `ancho_m` o menos de ella, en tramos de 0 a 30 m, de 30 a 100 m y de 100 m
   a `ancho_m`. Dentro de la vegetación la distancia es 0 y cae en el primer tramo.

Solo usa GDAL y numpy.
"""

import math

import numpy as np
from osgeo import gdal

from . import geo

PARAMETROS = {"ancho_m": 400.0, "parche_ha": 50.0}
COMBUSTIBLES = (10, 20, 30)  # árboles, matorral y pastizal en WorldCover
LIMITES_TRAMOS = (30.0, 100.0)
LEJOS = 1.0e9


def tramos(ancho_m):
    """[(desde, hasta), ...] en metros: los cortes de 30 y 100 m que quedan bajo el ancho, y el ancho al final."""
    cortes = [c for c in LIMITES_TRAMOS if c < ancho_m] + [float(ancho_m)]
    return list(zip([0.0] + cortes[:-1], cortes))


def nombre_tramo(desde, hasta):
    if not desde:
        return "dentro o a menos de {} m".format(_m(hasta))
    return "de {} a {} m".format(_m(desde), _m(hasta))


def _m(valor):
    return str(int(valor)) if float(valor).is_integer() else str(valor).replace(".", ",")


def vegetacion(clases, geotransform, srs_wkt, parche_ha=PARAMETROS["parche_ha"]):
    """Máscara booleana de vegetación combustible sin las manchas (ni los claros) de menos de `parche_ha`."""
    combustible = np.isin(np.asarray(clases), COMBUSTIBLES)
    celda_m2 = abs(geotransform[1] * geotransform[5])
    umbral = int(math.ceil(parche_ha * 10000.0 / celda_m2))
    if umbral <= 1 or not combustible.any():
        return combustible
    origen = geo.matriz_a_raster(combustible.astype(np.uint8), geotransform, srs_wkt)
    destino = geo.matriz_a_raster(np.zeros(combustible.shape, dtype=np.uint8), geotransform, srs_wkt)
    gdal.SieveFilter(origen.GetRasterBand(1), None, destino.GetRasterBand(1), umbral, 8)
    return destino.GetRasterBand(1).ReadAsArray().astype(bool)


def distancia(mascara, geotransform, srs_wkt, maximo):
    """Distancia en metros de cada celda a la celda verdadera más cercana; LEJOS más allá de `maximo`."""
    origen = geo.matriz_a_raster(mascara.astype(np.uint8), geotransform, srs_wkt)
    destino = geo.matriz_a_raster(np.zeros(mascara.shape, dtype=np.float32), geotransform, srs_wkt,
                                  gdal.GDT_Float32)
    gdal.ComputeProximity(origen.GetRasterBand(1), destino.GetRasterBand(1),
                          ["VALUES=1", "DISTUNITS=GEO", "MAXDIST={}".format(float(maximo)),
                           "NODATA={}".format(LEJOS)])
    return destino.GetRasterBand(1).ReadAsArray().astype(np.float64)


def zona_modelada(clases, geotransform, srs_wkt, parametros=None):
    """Tramo de cada celda (0 = fuera de la zona, 1 = el más cercano a la vegetación) y un resumen.

    `clases`: matriz de clases WorldCover (0 = sin dato).
    """
    p = dict(PARAMETROS)
    p.update(parametros or {})
    clases = np.asarray(clases)
    veg = vegetacion(clases, geotransform, srs_wkt, p["parche_ha"])
    celda_ha = abs(geotransform[1] * geotransform[5]) / 10000.0
    lista = tramos(p["ancho_m"])
    tramo = np.zeros(clases.shape, dtype=np.uint8)
    if veg.any():
        d = distancia(veg, geotransform, srs_wkt, p["ancho_m"])
        for i, (_desde, hasta) in reversed(list(enumerate(lista, start=1))):
            tramo[d <= hasta] = i
    tramo[clases == 0] = 0  # sin dato (mar fuera de los mosaicos)
    return tramo, {
        "tramos": lista,
        "vegetacion": veg,
        "vegetacion_ha": float(veg.sum() * celda_ha),
        "clases_ha": {int(c): float((veg & (clases == c)).sum() * celda_ha) for c in COMBUSTIBLES},
        "resolucion_m": abs(geotransform[1]),
    }


class MascaraRaster:
    """Dice en O(1) si un punto cae en una celda verdadera de la máscara (fuera de la grilla: no)."""

    def __init__(self, mascara, geotransform):
        self.matriz = np.asarray(mascara, dtype=bool)
        self.x0, self.dx, _a, self.y0, _b, self.dy = geotransform

    def contiene(self, x, y):
        col = int(math.floor((x - self.x0) / self.dx))
        fila = int(math.floor((y - self.y0) / self.dy))
        if 0 <= fila < self.matriz.shape[0] and 0 <= col < self.matriz.shape[1]:
            return bool(self.matriz[fila, col])
        return False
