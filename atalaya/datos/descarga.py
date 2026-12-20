"""Descargas HTTP con reintentos y caché en disco."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

AGENTE = "Atalaya/0.1 (plugin QGIS)"


class ErrorDescarga(RuntimeError):
    pass


def abrir(url, datos=None, timeout=120, intentos=3):
    """Respuesta HTTP (bytes) con reintentos ante fallas transitorias. Solo acepta URL https."""
    if urllib.parse.urlsplit(url).scheme.lower() != "https":
        raise ErrorDescarga("Solo se descarga por https: {}".format(url.split("?")[0]))
    ultimo = None
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, data=datos, headers={"User-Agent": AGENTE})
            # El esquema se comprobó arriba (solo https): no abre file:/ ni esquemas propios (Bandit B310).
            with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310
                return r.read()
        except urllib.error.HTTPError as e:
            ultimo = e
            if e.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, OSError) as e:
            ultimo = e
        time.sleep(2 * (i + 1))
    raise ErrorDescarga("No se pudo descargar {}: {}".format(url.split("?")[0], ultimo))


def json_url(url, parametros=None, datos=None, timeout=120, intentos=3):
    if parametros:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(parametros)
    cuerpo = abrir(url, datos=datos, timeout=timeout, intentos=intentos)
    try:
        return json.loads(cuerpo.decode("utf-8"))
    except ValueError:
        raise ErrorDescarga("Respuesta no válida de {}".format(url.split("?")[0]))


def en_cache(url, destino, dias=30, timeout=600):
    """Descarga `url` a `destino` si no existe o tiene más de `dias`; devuelve la ruta."""
    if os.path.exists(destino) and time.time() - os.path.getmtime(destino) < dias * 86400:
        return destino
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporal = destino + ".parcial"
    contenido = abrir(url, timeout=timeout)
    with open(temporal, "wb") as f:
        f.write(contenido)
    os.replace(temporal, destino)
    return destino


def carpeta_cache():
    """Caché compartida entre ejecuciones (fuera del repo y del proyecto QGIS)."""
    base = os.environ.get("ATALAYA_CACHE")
    if not base:
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache"), "atalaya")
    os.makedirs(base, exist_ok=True)
    return base
