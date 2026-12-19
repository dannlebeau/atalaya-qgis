"""Registro de cada ejecución: qué fuentes se usaron, cuándo, con qué licencia y con qué parámetros.

Se guarda como registro.json junto a los resultados, con la huella SHA-256 de cada archivo, para que cualquier
cifra de la ficha se pueda rastrear hasta su origen.
"""

import datetime
import hashlib
import json
import os


def ahora():
    return datetime.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


class Registro:
    def __init__(self, version, parametros):
        self.datos = {"herramienta": "Atalaya", "version": version, "inicio": ahora(),
                      "parametros": parametros, "fuentes": [], "eventos": [], "archivos": {}}

    def fuente(self, dato, fuente, url, licencia, nota="", fecha=None, cantidad=None):
        entrada = {"dato": dato, "fuente": fuente, "url": url, "licencia": licencia, "fecha": fecha or ahora()}
        if nota:
            entrada["nota"] = nota
        if cantidad is not None:
            entrada["cantidad"] = cantidad
        self.datos["fuentes"].append(entrada)
        return entrada

    def evento(self, texto):
        self.datos["eventos"].append({"hora": ahora(), "texto": texto})

    @property
    def fuentes(self):
        return self.datos["fuentes"]

    def guardar(self, carpeta, archivos):
        for ruta in archivos:
            if os.path.exists(ruta):
                self.datos["archivos"][os.path.basename(ruta)] = sha256(ruta)
        self.datos["fin"] = ahora()
        destino = os.path.join(carpeta, "registro.json")
        with open(destino, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, ensure_ascii=False, indent=1)
        return destino
