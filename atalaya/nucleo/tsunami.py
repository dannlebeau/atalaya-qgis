"""Zona de tsunami modelada por cota.

Una celda queda en la zona si cumple las tres condiciones:
1. su elevación es igual o menor que la cota;
2. está conectada con el mar por celdas que también están bajo la cota (8 vecinos): una hondonada interior bajo
   la cota pero rodeada de terreno más alto no se marca (el error típico del modelo de "bañera");
3. si se pidió un tope, está a esa distancia del mar o menos (en línea recta).

El mar son las celdas con elevación 0 o menor y las celdas sin dato: el Copernicus DEM aplana el océano a 0 m y
no publica las teselas que son solo mar.
"""

import numpy as np
from osgeo import gdal, ogr, osr

from . import geo


def mascara_mar(elevacion, nodata=None):
    mar = elevacion <= 0.0
    if np.issubdtype(elevacion.dtype, np.floating):
        mar |= np.isnan(elevacion)
    if nodata is not None:
        mar |= elevacion == nodata
    return mar


def _componentes_con_mar(bajo, mar, geotransform, srs_wkt):
    """Celdas de `bajo` cuya componente conexa (8 vecinos) toca alguna celda de `mar`.

    Se vectoriza la máscara con GDAL (cada componente es un polígono), se rasteriza de vuelta con el número de
    cada polígono y se quedan los números que aparecen sobre el mar.
    """
    ds = geo.matriz_a_raster(bajo.astype(np.uint8), geotransform, srs_wkt)
    banda = ds.GetRasterBand(1)
    mem = ogr.GetDriverByName("Memory").CreateDataSource("")
    srs = osr.SpatialReference(wkt=srs_wkt)
    capa = mem.CreateLayer("componentes", srs, ogr.wkbPolygon)
    capa.CreateField(ogr.FieldDefn("valor", ogr.OFTInteger))
    capa.CreateField(ogr.FieldDefn("numero", ogr.OFTInteger))
    gdal.Polygonize(banda, banda, capa, 0, ["8CONNECTED=8"])
    numero = 0
    capa.ResetReading()
    for f in capa:
        numero += 1
        f.SetField("numero", numero)
        capa.SetFeature(f)
    etiquetas = geo.matriz_a_raster(np.zeros(bajo.shape, dtype=np.int32), geotransform, srs_wkt, gdal.GDT_Int32)
    gdal.RasterizeLayer(etiquetas, [1], capa, options=["ATTRIBUTE=numero"])
    numeros = etiquetas.GetRasterBand(1).ReadAsArray()
    con_mar = np.unique(numeros[mar & bajo])
    con_mar = con_mar[con_mar > 0]
    return np.isin(numeros, con_mar) & bajo


def zona_modelada(elevacion, geotransform, srs_wkt, cota=30.0, tope_m=None, nodata=None):
    """Máscara booleana de la zona (sin el mar) y un resumen de lo que se hizo.

    `geotransform` y `srs_wkt` deben ser de un sistema métrico (UTM): el tope y las áreas van en metros.
    """
    elevacion = np.asarray(elevacion, dtype=np.float64)
    mar = mascara_mar(elevacion, nodata)
    if not mar.any():
        return np.zeros(elevacion.shape, dtype=bool), {"hay_mar": False}
    bajo = (elevacion <= cota) | mar
    if tope_m:
        mar_ds = geo.matriz_a_raster(mar.astype(np.uint8), geotransform, srs_wkt)
        dist_ds = geo.matriz_a_raster(np.zeros(elevacion.shape, dtype=np.float32), geotransform, srs_wkt,
                                      gdal.GDT_Float32)
        gdal.ComputeProximity(mar_ds.GetRasterBand(1), dist_ds.GetRasterBand(1), ["VALUES=1", "DISTUNITS=GEO"])
        bajo &= dist_ds.GetRasterBand(1).ReadAsArray() <= float(tope_m)
        bajo |= mar
    conectada = _componentes_con_mar(bajo, mar, geotransform, srs_wkt)
    zona = conectada & ~mar
    aisladas = (elevacion <= cota) & ~mar & ~conectada
    celda_ha = abs(geotransform[1] * geotransform[5]) / 10000.0
    return zona, {
        "hay_mar": True,
        "cota_m": float(cota),
        "tope_m": float(tope_m) if tope_m else None,
        "area_ha": float(zona.sum() * celda_ha),
        "area_aislada_ha": float(aisladas.sum() * celda_ha),
        "resolucion_m": abs(geotransform[1]),
    }


def vectorizar(mascara, geotransform, srs_wkt):
    """Máscara booleana → multipolígono OGR (en el SRS del raster)."""
    ds = geo.matriz_a_raster(mascara.astype(np.uint8), geotransform, srs_wkt)
    banda = ds.GetRasterBand(1)
    mem = ogr.GetDriverByName("Memory").CreateDataSource("")
    srs = osr.SpatialReference(wkt=srs_wkt)
    capa = mem.CreateLayer("zona", srs, ogr.wkbPolygon)
    capa.CreateField(ogr.FieldDefn("valor", ogr.OFTInteger))
    gdal.Polygonize(banda, banda, capa, 0, ["8CONNECTED=8"])
    resultado = ogr.Geometry(ogr.wkbMultiPolygon)
    for f in capa:
        g = f.GetGeometryRef()
        if g is not None and f.GetField("valor") == 1:
            resultado.AddGeometry(g.Clone())
    return geo.valida(resultado) if resultado.GetGeometryCount() else resultado


def comparar(modelada, referencia):
    """Coincidencia entre dos zonas (índice de Dice): 1 = iguales, 0 = no se tocan."""
    if modelada is None or referencia is None or modelada.IsEmpty() or referencia.IsEmpty():
        return None
    inter = modelada.Intersection(referencia)
    a, b, i = modelada.GetArea(), referencia.GetArea(), (0.0 if inter is None else inter.GetArea())
    return {
        "area_modelada_ha": a / 10000.0,
        "area_referencia_ha": b / 10000.0,
        "area_comun_ha": i / 10000.0,
        "dice": (2.0 * i / (a + b)) if (a + b) else None,
        "referencia_cubierta": (i / b) if b else None,
    }
