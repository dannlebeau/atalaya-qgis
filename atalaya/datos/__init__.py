"""Lectores de las fuentes de datos: descargan por comuna, guardan en caché y devuelven geometrías OGR."""

import json
import os

CARPETA = os.path.dirname(os.path.abspath(__file__))


def comunas():
    """Lista de comunas (cut, comuna, provincia, cod_region, region, bbox, senapred_tsunami)."""
    with open(os.path.join(CARPETA, "comunas.json"), encoding="utf-8") as f:
        return json.load(f)["comunas"]


def comuna(cut):
    for c in comunas():
        if c["cut"] == cut:
            return c
    raise KeyError("No existe la comuna " + str(cut))
