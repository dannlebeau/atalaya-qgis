"""Utilidades geográficas: sistemas de referencia, índice espacial simple y prueba rápida de pertenencia."""

import math

import numpy as np
from osgeo import gdal, ogr, osr

gdal.UseExceptions()
ogr.UseExceptions()
osr.UseExceptions()


def srs_epsg(codigo):
    """SpatialReference con orden de ejes x=lon, y=lat (el de los SIG), sin importar la versión de GDAL."""
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(int(codigo))
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def epsg_utm(lon, lat):
    """EPSG de la zona UTM WGS84 que contiene el punto (hemisferio sur: 327xx)."""
    zona = int(math.floor((lon + 180.0) / 6.0)) + 1
    return (32700 if lat < 0 else 32600) + zona


def transformador(origen, destino):
    for s in (origen, destino):
        s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return osr.CoordinateTransformation(origen, destino)


def reproyectar(geom, transformacion):
    g = geom.Clone()
    g.Transform(transformacion)
    return g


def valida(geom):
    """Corrige geometrías inválidas (muy comunes en cartografía censal) sin perder su área."""
    if geom is None or geom.IsEmpty():
        return geom
    g = geom
    if not geom.IsValid():
        try:
            g = geom.MakeValid()
        except (AttributeError, RuntimeError):
            g = geom.Buffer(0)
    # una intersección o una corrección puede dejar líneas o puntos sueltos junto a los polígonos
    if g is not None and g.GetGeometryType() == ogr.wkbGeometryCollection:
        poligonos = ogr.Geometry(ogr.wkbMultiPolygon)
        for i in range(g.GetGeometryCount()):
            parte = g.GetGeometryRef(i)
            if parte.GetGeometryType() in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
                poligonos = poligonos.Union(parte)
        g = poligonos
    return g


def bbox_reproyectado(bbox, transformacion, margen=0.0):
    """Reproyecta un recuadro (w, s, e, n) muestreando su borde y le suma un margen."""
    w, s, e, n = bbox
    xs, ys = [], []
    for i in range(21):
        t = i / 20.0
        for x, y in ((w + (e - w) * t, s), (w + (e - w) * t, n), (w, s + (n - s) * t), (e, s + (n - s) * t)):
            p = transformacion.TransformPoint(x, y)
            xs.append(p[0])
            ys.append(p[1])
    return min(xs) - margen, min(ys) - margen, max(xs) + margen, max(ys) + margen


class Indice:
    """Índice espacial de grilla: suficiente para decenas de miles de objetos y sin dependencias."""

    def __init__(self, celda):
        self.celda = float(celda)
        self.celdas = {}
        self.objetos = []

    def _rango(self, minx, maxx, miny, maxy):
        c = self.celda
        for i in range(int(math.floor(minx / c)), int(math.floor(maxx / c)) + 1):
            for j in range(int(math.floor(miny / c)), int(math.floor(maxy / c)) + 1):
                yield (i, j)

    def agregar(self, objeto, envolvente):
        """`envolvente` en el orden de OGR: (minx, maxx, miny, maxy)."""
        k = len(self.objetos)
        self.objetos.append(objeto)
        for clave in self._rango(*envolvente):
            self.celdas.setdefault(clave, []).append(k)

    def buscar(self, envolvente):
        vistos = set()
        for clave in self._rango(*envolvente):
            for k in self.celdas.get(clave, ()):
                if k not in vistos:
                    vistos.add(k)
                    yield self.objetos[k]

    def __len__(self):
        return len(self.objetos)


class MascaraZona:
    """La zona rasterizada a una grilla fina: dice en O(1) si un punto está dentro.

    Sirve para clasificar decenas de miles de nodos de la red de calles sin probar cada uno contra un
    multipolígono complejo.
    """

    def __init__(self, zona, srs, extension, resolucion=5.0):
        minx, miny, maxx, maxy = extension
        self.res = float(resolucion)
        self.x0, self.y0 = minx, maxy
        self.ancho = max(1, int(math.ceil((maxx - minx) / self.res)))
        self.alto = max(1, int(math.ceil((maxy - miny) / self.res)))
        ds = gdal.GetDriverByName("MEM").Create("", self.ancho, self.alto, 1, gdal.GDT_Byte)
        ds.SetGeoTransform((self.x0, self.res, 0, self.y0, 0, -self.res))
        ds.SetProjection(srs.ExportToWkt())
        ds.GetRasterBand(1).Fill(0)
        if zona is not None and not zona.IsEmpty():
            mem = ogr.GetDriverByName("Memory").CreateDataSource("")
            capa = mem.CreateLayer("zona", srs, ogr.wkbMultiPolygon)
            f = ogr.Feature(capa.GetLayerDefn())
            f.SetGeometry(zona)
            capa.CreateFeature(f)
            gdal.RasterizeLayer(ds, [1], capa, burn_values=[1])
        self.matriz = ds.GetRasterBand(1).ReadAsArray().astype(bool)

    def contiene(self, x, y):
        col = int((x - self.x0) / self.res)
        fila = int((self.y0 - y) / self.res)
        if 0 <= fila < self.alto and 0 <= col < self.ancho:
            return bool(self.matriz[fila, col])
        return False


def area_ha(geom):
    return 0.0 if geom is None or geom.IsEmpty() else geom.GetArea() / 10000.0


def multipoligono(geoms):
    """Une una lista de polígonos en un solo multipolígono válido."""
    union = None
    for g in geoms:
        if g is None or g.IsEmpty():
            continue
        g = valida(g)
        union = g.Clone() if union is None else union.Union(g)
    if union is None:
        return ogr.Geometry(ogr.wkbMultiPolygon)
    if union.GetGeometryType() in (ogr.wkbPolygon, ogr.wkbPolygon25D):
        union = ogr.ForceToMultiPolygon(union)
    return union


def matriz_a_raster(matriz, geotransform, srs_wkt, tipo=gdal.GDT_Byte):
    alto, ancho = matriz.shape
    ds = gdal.GetDriverByName("MEM").Create("", ancho, alto, 1, tipo)
    ds.SetGeoTransform(geotransform)
    ds.SetProjection(srs_wkt)
    ds.GetRasterBand(1).WriteArray(np.asarray(matriz))
    return ds
