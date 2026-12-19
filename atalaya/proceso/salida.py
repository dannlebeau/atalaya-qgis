"""Escritura de capas en un GeoPackage."""

from osgeo import ogr

TIPOS = {int: ogr.OFTInteger64, float: ogr.OFTReal, str: ogr.OFTString}


def escribir(ruta, nombre, srs, tipo_geom, filas, campos=None):
    """`filas`: lista de (geometría, dict). `campos`: lista de (nombre, tipo python); si falta se deduce."""
    ds = ogr.Open(ruta, 1) if _existe(ruta) else ogr.GetDriverByName("GPKG").CreateDataSource(ruta)
    if ds.GetLayerByName(nombre) is not None:
        ds.DeleteLayer(nombre)
    capa = ds.CreateLayer(nombre, srs, tipo_geom, ["OVERWRITE=YES"])
    if campos is None:
        campos = []
        vistos = set()
        for _g, atributos in filas:
            for k, v in atributos.items():
                if k not in vistos and v is not None:
                    vistos.add(k)
                    campos.append((k, type(v) if type(v) in TIPOS else str))
    for nombre_campo, tipo in campos:
        capa.CreateField(ogr.FieldDefn(nombre_campo[:60], TIPOS.get(tipo, ogr.OFTString)))
    definicion = capa.GetLayerDefn()
    capa.StartTransaction()
    for geom, atributos in filas:
        f = ogr.Feature(definicion)
        for nombre_campo, tipo in campos:
            v = atributos.get(nombre_campo)
            if v is None:
                continue
            f.SetField(nombre_campo[:60], v if tipo in (int, float) else str(v))
        if geom is not None:
            g = geom.Clone()
            if tipo_geom == ogr.wkbMultiPolygon and g.GetGeometryType() == ogr.wkbPolygon:
                g = ogr.ForceToMultiPolygon(g)
            f.SetGeometry(g)
        capa.CreateFeature(f)
    capa.CommitTransaction()
    ds = None
    return len(filas)


def _existe(ruta):
    import os
    return os.path.exists(ruta)
