"""Capas oficiales publicadas como servicios ArcGIS REST: SHOA (vía BCN) y SENAPRED."""

import json

from osgeo import ogr

from . import descarga
from ..nucleo import geo

SHOA_INUNDACION = {
    "url": "https://arcgiswebad.bcn.cl/arcgis/rest/services/SIIT/Tsunamis/FeatureServer/1",
    "dato": "Inundación por tsunami (cartas SHOA)",
    "fuente": "SHOA, cartas de inundación por tsunami (CITSU), publicadas por la BCN (SIIT)",
    "licencia": "Información pública del Estado de Chile: citar SHOA y BCN",
}
SENAPRED_EVACUACION = {
    "url": "https://services5.arcgis.com/i7S5PSnIJAUcWvSE/arcgis/rest/services/Amenaza_por_Tsunami_2024/FeatureServer/3",
    "dato": "Área de evacuación por tsunami",
    "fuente": "SENAPRED, Visor Chile Preparado (2024); SENAPRED indica que su despliegue es referencial",
    "licencia": "Información pública del Estado de Chile: citar SENAPRED",
}
SENAPRED_PUNTOS = {
    "url": "https://services5.arcgis.com/i7S5PSnIJAUcWvSE/arcgis/rest/services/Amenaza_por_Tsunami_2024/FeatureServer/0",
    "dato": "Puntos de encuentro por tsunami",
    "fuente": "SENAPRED, Visor Chile Preparado (2024)",
    "licencia": "Información pública del Estado de Chile: citar SENAPRED",
}


def consultar(servicio, bbox_wgs84, srs_destino, recorte=None, tamano_pagina=1000):
    """Objetos del servicio que tocan el recuadro, reproyectados y (si se da) recortados a `recorte`.

    Devuelve lista de (geometría, atributos).
    """
    w, s, e, n = bbox_wgs84
    a_destino = geo.transformador(geo.srs_epsg(4326), srs_destino)
    resultado = []
    desplazamiento = 0
    while True:
        datos = descarga.json_url(servicio["url"] + "/query", {
            "f": "geojson", "where": "1=1", "outFields": "*", "outSR": 4326,
            "geometry": "{},{},{},{}".format(w, s, e, n), "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "resultOffset": desplazamiento,
            "resultRecordCount": tamano_pagina,
        }, timeout=180)
        if "error" in datos:
            raise descarga.ErrorDescarga("{}: {}".format(servicio["dato"], datos["error"].get("message")))
        objetos = datos.get("features", [])
        for obj in objetos:
            if not obj.get("geometry"):
                continue
            g = ogr.CreateGeometryFromJson(json.dumps(obj["geometry"]))
            if g is None:
                continue
            g = geo.valida(geo.reproyectar(g, a_destino))
            if recorte is not None:
                if not g.Intersects(recorte):
                    continue
                if g.GetDimension() == 2:
                    g = g.Intersection(recorte)
            if g is None or g.IsEmpty():
                continue
            resultado.append((g, obj.get("properties") or {}))
        if len(objetos) < tamano_pagina and not datos.get("exceededTransferLimit"):
            break
        desplazamiento += len(objetos)
        if not objetos:
            break
    return resultado


