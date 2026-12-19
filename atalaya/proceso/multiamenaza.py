"""Proceso completo de multiamenaza para una comuna.

1. Tsunami, aluvión e incendio forestal con los ajustes actuales, cada uno en su subcarpeta con su propia ficha.
   Si ya se calcularon con los mismos ajustes, se usan esos resultados. Una amenaza que no aplica a la comuna
   (sin costa, sin quebradas o sin vegetación combustible) queda como "no aplica".
2. La zona de cada amenaza es la de su ficha: tsunami, la principal (SENAPRED donde existe; si no, la modelada);
   aluvión, la modelada; incendio, la franja completa.
3. Se parte la comuna en combinaciones de amenazas (nucleo.multiamenaza), sin pesos.
4. Población de cada combinación y número de amenazas que tocan cada manzana.
5. GeoPackage, ficha en lenguaje simple y registro de fuentes.

No calcula un tiempo para salir propio: cada amenaza obliga a salir en otra dirección y eso lo dice cada ficha.
"""

import datetime
import os

from osgeo import ogr

from .. import datos, version
from ..datos import censo, descarga, edificios
from ..nucleo import ficha, geo, multiamenaza, poblacion, registro
from . import aluvion, incendio, salida, tsunami
from .tsunami import Cancelado, _bbox_wgs84

PROCESOS = {"tsunami": tsunami, "aluvion": aluvion, "incendio": incendio}
NO_APLICA = (tsunami.SinCosta, aluvion.SinQuebradas, incendio.SinVegetacion)
PARAMETROS = dict(tsunami.PARAMETROS)
PARAMETROS.update(aluvion.PARAMETROS)
PARAMETROS.update(incendio.PARAMETROS)
# Parte de la barra de avance de cada amenaza (desde, hasta).
AVANCE = {"tsunami": (0, 30), "aluvion": (30, 55), "incendio": (55, 82)}
CAPA_TSUNAMI = {"senapred": "area_evacuacion_senapred", "modelada": "zona_modelada"}

LIMITACIONES = [
    "No es un modelo nuevo: superpone las zonas de las fichas de tsunami, aluvión e incendio forestal, con sus "
    "mismas limitaciones.",
    "No pondera las amenazas: cuenta cuántas alcanzan cada lugar, sin decir que una pese más que otra ni cuál es "
    "más probable.",
    "La superposición dice dónde se repiten las zonas, no que las amenazas vayan a ocurrir al mismo tiempo.",
    "No hay un tiempo para salir conjunto: cada amenaza obliga a salir en otra dirección (del tsunami hacia arriba, "
    "del incendio lejos de la vegetación). Ese tiempo está en la ficha de cada amenaza.",
    "La población es la que vive en cada manzana según el Censo 2024, no la que está ahí a la hora del evento.",
    "Las manzanas partidas se reparten según las huellas de edificios de Microsoft, que no detectan todos los "
    "edificios; donde no hay ninguno, se reparte según el área.",
]


class SinAmenazas(RuntimeError):
    pass


def parametros_de(amenaza, p):
    """Los ajustes que usa una amenaza, sacados de los de multiamenaza."""
    return {k: p[k] for k in PROCESOS[amenaza].PARAMETROS if k in p}


def _zona(amenaza, r):
    """Zona de la ficha de una amenaza, leída de su GeoPackage."""
    capa = CAPA_TSUNAMI[r["zona_principal"]] if amenaza == "tsunami" else "zona_" + amenaza
    ds = ogr.Open(r["gpkg"])
    lyr = ds.GetLayerByName(capa) if ds is not None else None
    if lyr is None:
        return None
    geoms = [f.GetGeometryRef().Clone() for f in lyr if f.GetGeometryRef() is not None]
    ds = None
    return geo.multipoligono(geoms)


def _descripcion(amenaza, r):
    if amenaza == "tsunami":
        return ficha.EN_FRASE[r["zona_principal"]]
    if amenaza == "aluvion":
        return "la zona modelada de aluvión"
    return "la franja de interfaz de {} m".format(ficha.numero(r["parametros"]["ancho_m"]))


def _enlace(ruta, carpeta):
    """Ruta de la ficha de una amenaza relativa a la de multiamenaza, para el enlace del HTML."""
    try:
        return os.path.relpath(ruta, carpeta).replace(os.sep, "/")
    except ValueError:  # otra unidad en Windows
        return "file:///" + os.path.abspath(ruta).replace(os.sep, "/")


def ejecutar(cut, carpeta, parametros=None, cache=None, avance=None, cancelado=None, previos=None):
    """Corre el análisis y deja en `carpeta`: multiamenaza.gpkg, ficha.html, registro.json y una subcarpeta por
    amenaza calculada aquí.

    `previos`: amenaza → resultado ya calculado con los mismos ajustes (se usa si su GeoPackage existe).
    """
    p = dict(PARAMETROS)
    p.update(parametros or {})
    avance = avance or (lambda pct, texto: None)
    cancelado = cancelado or (lambda: False)
    cache = cache or descarga.carpeta_cache()
    previos = previos or {}
    os.makedirs(carpeta, exist_ok=True)

    def paso(pct, texto):
        if cancelado():
            raise Cancelado("Cancelado por el usuario")
        reg.evento(texto)
        avance(pct, texto)

    c = datos.comuna(cut)
    w, s, e, n = c["bbox"]
    srs = geo.srs_epsg(geo.epsg_utm((w + e) / 2, (s + n) / 2))
    reg = registro.Registro(version(), dict(p, amenaza="multiamenaza", cut=cut, comuna=c["comuna"],
                                            srs=srs.GetAuthorityCode(None)))
    avisos = []

    # 1. Cada amenaza
    sub = {}
    estados = {}
    for a, proceso in PROCESOS.items():
        nombre = multiamenaza.NOMBRES[a]
        desde, hasta = AVANCE[a]
        previo = previos.get(a)
        if previo and os.path.exists(previo.get("gpkg", "")):
            paso(desde, "Usando el resultado de {} ya calculado".format(nombre))
            sub[a], reutilizado = previo, True
        else:
            def avance_sub(pct, texto, desde=desde, hasta=hasta, nombre=nombre):
                avance(int(desde + (hasta - desde) * pct / 100.0), "{}: {}".format(nombre.capitalize(), texto))

            paso(desde, "Calculando {}".format(nombre))
            try:
                sub[a] = proceso.ejecutar(cut, os.path.join(carpeta, a), parametros_de(a, p), cache=cache,
                                          avance=avance_sub, cancelado=cancelado)
            except NO_APLICA as err:
                sub[a] = None
                estados[a] = {"aplica": False, "motivo": str(err)}
                continue
            reutilizado = False
        r = sub[a]
        principal = r["zonas"][r["zona_principal"]]
        estados[a] = {"aplica": True, "zona": _descripcion(a, r), "area_ha": principal["area_ha"],
                      "personas": principal["totales"]["n_per"], "ficha": _enlace(r["ficha"], carpeta),
                      "reutilizado": reutilizado}

    zonas = {a: _zona(a, r) for a, r in sub.items() if r is not None}
    if not any(g is not None and not g.IsEmpty() for g in zonas.values()):
        raise SinAmenazas("Con estos ajustes, ninguna de las tres amenazas (tsunami, aluvión e incendio forestal) "
                          "tiene zona en {}.".format(ficha.nombre_propio(c["comuna"])))

    # 2. Combinaciones
    paso(84, "Superponiendo las zonas de las amenazas")
    piezas = multiamenaza.combinaciones(zonas)
    union = geo.multipoligono([g for g in zonas.values() if g is not None])

    # 3. Población
    paso(88, "Calculando la población de cada combinación de amenazas")
    gpkg = censo.gpkg_region(c["cod_region"], cache)
    limite = censo.limite_comuna(gpkg, cut, srs)
    manzanas = censo.manzanas(gpkg, cut, srs)
    poblacion_comuna = sum(m["n_per"] or 0 for m in manzanas)
    reg.fuente("Límite comunal, manzanas y entidades rurales", censo.FUENTE, censo.url_region(c["cod_region"]),
               censo.LICENCIA, cantidad=len(manzanas))
    indice_edificios = poblacion.Edificios()
    try:
        huellas, urls = edificios.cargar(_bbox_wgs84(union, srs, 300), srs, cache)
        for h in huellas:
            indice_edificios.agregar(h)
        reg.fuente("Huellas de edificios", edificios.FUENTE, ", ".join(urls) or edificios.INDICE,
                   edificios.LICENCIA, cantidad=len(huellas))
    except descarga.ErrorDescarga as err:
        avisos.append("No se pudieron descargar los edificios ({}): las manzanas partidas se reparten por área."
                      .format(err))
    combinaciones = []
    filas_por_combinacion = []
    for amenazas, g in piezas:
        filas, totales = poblacion.exponer(manzanas, g, indice_edificios)
        filas_por_combinacion.append((amenazas, filas))
        combinaciones.append({"amenazas": list(amenazas), "nombre": multiamenaza.nombre(amenazas),
                              "n": len(amenazas), "area_ha": geo.area_ha(g), "totales": totales})
    por_numero = {}
    for cb in combinaciones:
        t = por_numero.setdefault(cb["n"], {"area_ha": 0.0, "n_per": 0.0})
        t["area_ha"] += cb["area_ha"]
        t["n_per"] += cb["totales"]["n_per"]
    manzanas_amenazas = multiamenaza.por_manzana(filas_por_combinacion)

    # 4. Salidas
    paso(94, "Guardando capas, ficha y registro")
    ruta_gpkg = os.path.join(carpeta, "multiamenaza.gpkg")
    if os.path.exists(ruta_gpkg):
        os.remove(ruta_gpkg)
    salida.escribir(ruta_gpkg, "limite_comunal", srs, ogr.wkbMultiPolygon,
                    [(limite, {"cut": cut, "comuna": c["comuna"]})])
    salida.escribir(ruta_gpkg, "zona_multiamenaza", srs, ogr.wkbMultiPolygon,
                    [(g, {"combinacion": cb["nombre"], "n_amenazas": cb["n"],
                          "tsunami": int("tsunami" in cb["amenazas"]), "aluvion": int("aluvion" in cb["amenazas"]),
                          "incendio": int("incendio" in cb["amenazas"]), "area_ha": round(cb["area_ha"], 2),
                          "personas": round(cb["totales"]["n_per"], 1)})
                     for (_a, g), cb in zip(piezas, combinaciones)],
                    [("combinacion", str), ("n_amenazas", int), ("tsunami", int), ("aluvion", int),
                     ("incendio", int), ("area_ha", float), ("personas", float)])
    # Cada manzana se parte por combinación: una manzana grande que toca dos amenazas en un rincón no se pinta
    # entera con dos. n_amenazas_manzana dice cuántas tocan la manzana completa.
    filas_m = []
    for (amenazas, g), (_a, filas) in zip(piezas, filas_por_combinacion):
        for i, fila in enumerate(filas):
            if fila["fraccion"] <= 0:
                continue
            m = manzanas[i]
            parte = m["geom"] if fila["metodo"] == "dentro" else geo.valida(m["geom"].Intersection(g))
            if parte is None or parte.IsEmpty() or parte.GetDimension() < 2:
                continue
            total = manzanas_amenazas[i][0]
            filas_m.append((parte, {
                "manzent": m["manzent"], "tipo": m["tipo"], "localidad": m["localidad"], "entidad": m["entidad"],
                "n_per": m["n_per"], "n_amenazas": len(amenazas), "amenazas": multiamenaza.nombre(amenazas),
                "personas_expuestas": round(fila["exp_n_per"] or 0.0, 2), "fraccion": round(fila["fraccion"], 4),
                "n_amenazas_manzana": len(total), "amenazas_manzana": multiamenaza.nombre(total)}))
    salida.escribir(ruta_gpkg, "manzanas_multiamenaza", srs, ogr.wkbMultiPolygon, filas_m,
                    [("manzent", str), ("tipo", str), ("localidad", str), ("entidad", str), ("n_per", float),
                     ("n_amenazas", int), ("amenazas", str), ("personas_expuestas", float), ("fraccion", float),
                     ("n_amenazas_manzana", int), ("amenazas_manzana", str)])

    fuentes = list(reg.fuentes)
    vistas = {(f["dato"], f["fuente"]) for f in fuentes}
    for r in sub.values():
        for f in (r or {}).get("fuentes", []):
            if (f["dato"], f["fuente"]) not in vistas:
                vistas.add((f["dato"], f["fuente"]))
                fuentes.append(f)
    resultado = {
        "amenaza": "multiamenaza", "cut": cut, "comuna": ficha.nombre_propio(c["comuna"]),
        "region": ficha.nombre_propio(c["region"]), "version": version(),
        "fecha": datetime.date.today().strftime("%d-%m-%Y"), "parametros": p, "amenazas": estados,
        "combinaciones": combinaciones, "por_numero": por_numero, "area_ha": geo.area_ha(union),
        "personas": sum(t["n_per"] for t in por_numero.values()), "poblacion_comuna": poblacion_comuna,
        "avisos": avisos, "limitaciones": LIMITACIONES, "fuentes": fuentes,
    }
    ruta_ficha = os.path.join(carpeta, "ficha.html")
    with open(ruta_ficha, "w", encoding="utf-8") as f:
        f.write(ficha.generar_multiamenaza(resultado))
    reg.datos["fuentes"] = fuentes
    reg.datos["resultado"] = {k: resultado[k] for k in ("amenazas", "combinaciones", "por_numero", "area_ha",
                                                         "personas", "poblacion_comuna", "avisos")}
    reg.guardar(carpeta, [ruta_gpkg, ruta_ficha])
    avance(100, "Listo")
    resultado.update({"gpkg": ruta_gpkg, "ficha": ruta_ficha, "carpeta": carpeta, "subresultados": sub})
    return resultado
