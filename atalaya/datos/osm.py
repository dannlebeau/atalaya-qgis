"""Calles, pasajes, senderos y escaleras de OpenStreetMap vía Overpass, para medir la distancia caminando."""

import json
import os
import time
import urllib.parse

from . import descarga
from ..nucleo import geo

SERVIDORES = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
FUENTE = "OpenStreetMap (calles, pasajes, senderos y escaleras), vía Overpass"
LICENCIA = "ODbL 1.0: citar \"© OpenStreetMap contributors\""
# Se excluyen las vías donde no se camina: autopistas, en construcción o proyectadas.
CONSULTA = """[out:json][timeout:300];
way["highway"]["highway"!~"^(motorway|motorway_link|construction|proposed|raceway|bus_guideway|abandoned)$"]
   ["foot"!="no"]["access"!~"^(private|no)$"]({s},{w},{n},{e});
out geom;"""


def calles(bbox_wgs84, cache=None, dias=30):
    """Líneas (lista de [lon, lat]) de la red caminable del recuadro, con caché por recuadro."""
    cache = cache or descarga.carpeta_cache()
    w, s, e, n = [round(v, 4) for v in bbox_wgs84]
    ruta = os.path.join(cache, "osm", "calles_{}_{}_{}_{}.json".format(w, s, e, n))
    if os.path.exists(ruta) and time.time() - os.path.getmtime(ruta) < dias * 86400:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    cuerpo = urllib.parse.urlencode({"data": CONSULTA.format(w=w, s=s, e=e, n=n)}).encode()
    errores = []
    for servidor in SERVIDORES:
        try:
            datos = descarga.json_url(servidor, datos=cuerpo, timeout=360, intentos=2)
            break
        except descarga.ErrorDescarga as err:
            errores.append(str(err))
    else:
        raise descarga.ErrorDescarga("Overpass no respondió: " + " | ".join(errores))
    lineas = [[[p["lon"], p["lat"]] for p in el["geometry"]]
              for el in datos.get("elements", []) if el.get("type") == "way" and el.get("geometry")]
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(lineas, f)
    return lineas


def a_metrico(lineas, srs_destino):
    t = geo.transformador(geo.srs_epsg(4326), srs_destino)
    return [[t.TransformPoint(lon, lat)[:2] for lon, lat in linea] for linea in lineas]
