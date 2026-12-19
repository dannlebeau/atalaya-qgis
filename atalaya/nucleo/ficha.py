"""Ficha en lenguaje simple (HTML) con las tres respuestas, sus fuentes y lo que hay que tener en cuenta.

Regla: la ficha describe, no califica. Dice qué queda dentro de qué zona, con qué datos y con qué método; no
dice si un lugar es "seguro" ni juzga a nadie.
"""

import html

from .poblacion import VARIABLES

BANDAS = [(0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, None)]

NOMBRES_ZONA = {
    "senapred": "Área de evacuación por tsunami (SENAPRED)",
    "shoa": "Inundación por tsunami de las cartas SHOA",
    "modelada": "Zona modelada por cota",
}
# La misma zona dentro de una frase, con su artículo.
EN_FRASE = {
    "senapred": "el área de evacuación de SENAPRED",
    "shoa": "la inundación de las cartas SHOA",
    "modelada": "la zona modelada por cota",
}


def dentro_de(clave):
    frase = EN_FRASE[clave]
    return "del" + frase[2:] if frase.startswith("el ") else "de " + frase


MINUSCULAS = {"de", "del", "la", "las", "los", "y", "el", "en"}


def nombre_propio(texto):
    """'ARICA Y PARINACOTA' -> 'Arica y Parinacota' (el INE publica los nombres en mayúsculas)."""
    def mayuscula(w):
        return "'".join(p[:1].upper() + p[1:] for p in w.split("'"))

    palabras = (texto or "").lower().split()
    return " ".join(w if (i and w in MINUSCULAS) else mayuscula(w) for i, w in enumerate(palabras))


def numero(valor, decimales=0):
    """Formato chileno: punto para miles y coma para decimales."""
    if valor is None:
        return "sin dato"
    texto = "{:,.{d}f}".format(float(valor), d=decimales)
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def banda(minutos):
    for desde, hasta in BANDAS:
        if hasta is None or minutos < hasta:
            return (desde, hasta)
    return BANDAS[-1]


def nombre_banda(b):
    desde, hasta = b
    return "{} minutos o más".format(desde) if hasta is None else "de {} a {} minutos".format(desde, hasta)


def _e(t):
    return html.escape(str(t))


def _tabla(encabezados, filas):
    cab = "".join("<th>{}</th>".format(_e(h)) for h in encabezados)
    cuerpo = "".join("<tr>{}</tr>".format("".join("<td>{}</td>".format(c) for c in f)) for f in filas)
    return "<table><thead><tr>{}</tr></thead><tbody>{}</tbody></table>".format(cab, cuerpo)


ESTILO = """
body{font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#1b2430;line-height:1.5}
h1{font-size:1.5em;margin-bottom:0} .sub{color:#5a6573;margin-top:4px}
h2{font-size:1.15em;margin-top:28px;border-bottom:2px solid #1f6f8b;padding-bottom:4px}
.dato{font-size:1.25em;font-weight:600}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:.93em}
th,td{border:1px solid #cfd6de;padding:5px 8px;text-align:left} th{background:#eef3f7}
td:nth-child(n+2){text-align:right}
.nota{color:#5a6573;font-size:.9em} .aviso{background:#fff6dd;border-left:4px solid #d9a400;padding:6px 10px}
"""


def generar(r):
    """`r`: diccionario del resultado (ver proceso.tsunami). Devuelve el HTML completo."""
    p = r["parametros"]
    zonas = r["zonas"]
    principal = r["zona_principal"]
    partes = [
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Tsunami: {}</title><style>{}</style>"
        "</head><body>".format(_e(r["comuna"]), ESTILO),
        "<h1>Exposición a tsunami: {}</h1>".format(_e(r["comuna"])),
        "<p class='sub'>Región {} · comuna {} · generada el {} con Atalaya {}</p>".format(
            _e(r["region"]), _e(r["cut"]), _e(r["fecha"]), _e(r["version"])),
    ]
    for aviso in r.get("avisos", []):
        partes.append("<p class='aviso'>{}</p>".format(_e(aviso)))

    # 1. Dónde
    partes.append("<h2>1. ¿Dónde puede llegar el agua?</h2>")
    filas = []
    for clave in ("senapred", "shoa", "modelada"):
        z = zonas.get(clave)
        if not z:
            continue
        if z.get("disponible"):
            filas.append([_e(NOMBRES_ZONA[clave]), numero(z["area_ha"], 1) + " ha", _e(z.get("detalle", ""))])
        else:
            filas.append([_e(NOMBRES_ZONA[clave]), "no disponible", _e(z.get("detalle", ""))])
    partes.append(_tabla(["Zona", "Superficie en la comuna", "Detalle"], filas))
    partes.append("<p>La población y el tiempo para salir caminando se calculan sobre <b>{}</b>.</p>".format(
        _e(EN_FRASE[principal])))
    comp = r.get("comparacion")
    if comp:
        partes.append(
            "<p class='nota'>La zona modelada cubre el {} % {}. Su coincidencia (índice de Dice, donde 100 % es "
            "igual) es de {} %.</p>".format(
                numero(100 * comp["referencia_cubierta"], 0), _e(dentro_de(comp["referencia"])),
                numero(100 * comp["dice"], 0)))

    # 2. A quién
    partes.append("<h2>2. ¿A quién le llega?</h2>")
    disponibles = [c for c in ("senapred", "shoa", "modelada") if zonas.get(c, {}).get("disponible")]
    if disponibles:
        z0 = zonas[principal]["totales"]
        partes.append("<p class='dato'>{} personas viven dentro {}.</p>".format(
            numero(z0["n_per"]), _e(dentro_de(principal))))
        filas = []
        for v, texto in VARIABLES.items():
            filas.append([_e(texto.capitalize())] + [numero(zonas[c]["totales"][v]) for c in disponibles])
        filas.append(["Manzanas y entidades tocadas"] + [numero(zonas[c]["totales"]["manzanas_expuestas"])
                                                          for c in disponibles])
        partes.append(_tabla(["Censo 2024"] + [NOMBRES_ZONA[c] for c in disponibles], filas))
        metodos = zonas[principal]["totales"]["metodos"]
        partes.append(
            "<p class='nota'>De las manzanas y entidades tocadas por la zona principal, {} quedan enteras dentro, "
            "{} partidas se repartieron según sus edificios y {} partidas sin edificios registrados se "
            "repartieron según su área. Población de la comuna en la cartografía del INE: {} personas.</p>".format(
                numero(metodos["dentro"]), numero(metodos["edificios"]), numero(metodos["area"]),
                numero(r["poblacion_comuna"])))

    # 3. Cuánto tiempo
    partes.append("<h2>3. ¿Cuánto se demora en salir caminando?</h2>")
    ev = r.get("evacuacion")
    if ev:
        velocidades = p["velocidades"]
        filas = []
        for b in BANDAS:
            filas.append([_e(nombre_banda(b))] + [numero(ev["bandas"][str(v)].get(nombre_banda(b), 0))
                                                   for v in velocidades])
        if ev["sin_ruta_personas"]:
            filas.append(["Sin camino por calles hasta salir de la zona"] +
                         [numero(ev["sin_ruta_personas"]) for _ in velocidades])
        partes.append("<p>Tiempo caminando por calles y senderos desde cada manzana hasta el borde de la zona, "
                      "según la velocidad de marcha. Cada cifra son personas (Censo 2024).</p>")
        partes.append(_tabla(["Tiempo"] + ["a {} m/s".format(numero(v, 1)) for v in velocidades], filas))
        if p.get("minutos_disponibles"):
            for v in velocidades:
                partes.append("<p class='dato'>A {} m/s, {} personas viven en manzanas desde donde se tarda más "
                              "de {} minutos.</p>".format(numero(v, 1), numero(ev["sobre_limite"][str(v)]),
                                                          numero(p["minutos_disponibles"])))
        partes.append("<p class='nota'>La velocidad de {} m/s corresponde a una persona sin dificultades; la de {} "
                      "m/s, a una persona mayor o con movilidad reducida. Se mide la distancia por la red, no en "
                      "línea recta, y sin congestión ni demora en reaccionar.</p>".format(
                          numero(velocidades[0], 1), numero(velocidades[-1], 1)))
    else:
        partes.append("<p>No se pudo calcular: {}</p>".format(_e(r.get("evacuacion_nota", "sin red de calles"))))

    # Lo que hay que tener en cuenta
    partes.append("<h2>Qué tener en cuenta</h2><ul>")
    for t in r.get("limitaciones", []):
        partes.append("<li>{}</li>".format(_e(t)))
    partes.append("</ul>")

    # Parámetros y fuentes
    partes.append("<h2>Parámetros</h2>")
    partes.append(_tabla(["Parámetro", "Valor"], [
        ["Cota de la zona modelada", numero(p["cota_m"]) + " m"],
        ["Distancia máxima a la costa", numero(p["tope_m"]) + " m" if p.get("tope_m") else "sin tope"],
        ["Velocidades de marcha", " y ".join(numero(v, 1) for v in p["velocidades"]) + " m/s"],
        ["Minutos disponibles", numero(p["minutos_disponibles"]) if p.get("minutos_disponibles") else "no indicado"],
    ]))
    partes.append("<h2>Fuentes</h2>")
    partes.append(_tabla(["Dato", "Fuente", "Consulta", "Licencia"], [
        [_e(f["dato"]), _e(f["fuente"]), _e(f.get("fecha", "")), _e(f.get("licencia", ""))]
        for f in r["fuentes"]]))
    partes.append("<p class='nota'>Herramienta de análisis preliminar: no reemplaza las cartas de inundación "
                  "del SHOA, los planes de evacuación de SENAPRED ni las instrucciones de la autoridad.</p>")
    partes.append("</body></html>")
    return "".join(partes)


def _quien_y_cuanto(r, frase_zona, partes):
    """Secciones 2 y 3, comunes a las amenazas con una sola zona."""
    p = r["parametros"]
    z0 = r["zonas"][r["zona_principal"]]["totales"]
    partes.append("<h2>2. ¿A quién le llega?</h2>")
    partes.append("<p class='dato'>{} personas viven dentro {}.</p>".format(numero(z0["n_per"]), _e(frase_zona)))
    filas = [[_e(texto.capitalize()), numero(z0[v])] for v, texto in VARIABLES.items()]
    filas.append(["Manzanas y entidades tocadas", numero(z0["manzanas_expuestas"])])
    partes.append(_tabla(["Censo 2024", "Dentro de la zona"], filas))
    m = z0["metodos"]
    partes.append(
        "<p class='nota'>De las manzanas y entidades tocadas por la zona, {} quedan enteras dentro, {} partidas se "
        "repartieron según sus edificios y {} partidas sin edificios registrados se repartieron según su área. "
        "Población de la comuna en la cartografía del INE: {} personas.</p>".format(
            numero(m["dentro"]), numero(m["edificios"]), numero(m["area"]), numero(r["poblacion_comuna"])))
    partes.append("<h2>3. ¿Cuánto se demora en salir caminando?</h2>")
    ev = r.get("evacuacion")
    if not ev:
        partes.append("<p>No se pudo calcular: {}</p>".format(_e(r.get("evacuacion_nota") or "sin red de calles")))
        return
    velocidades = p["velocidades"]
    filas = [[_e(nombre_banda(b))] + [numero(ev["bandas"][str(v)].get(nombre_banda(b), 0)) for v in velocidades]
             for b in BANDAS]
    if ev["sin_ruta_personas"]:
        filas.append(["Sin camino por calles hasta salir de la zona"] +
                     [numero(ev["sin_ruta_personas"]) for _ in velocidades])
    partes.append("<p>Tiempo caminando por calles y senderos desde cada manzana hasta el borde de la zona, según la "
                  "velocidad de marcha. Cada cifra son personas (Censo 2024).</p>")
    partes.append(_tabla(["Tiempo"] + ["a {} m/s".format(numero(v, 1)) for v in velocidades], filas))
    if p.get("minutos_disponibles"):
        for v in velocidades:
            partes.append("<p class='dato'>A {} m/s, {} personas viven en manzanas desde donde se tarda más de {} "
                          "minutos.</p>".format(numero(v, 1), numero(ev["sobre_limite"][str(v)]),
                                                numero(p["minutos_disponibles"])))


def _cierre(r, parametros, partes, aviso_final):
    partes.append("<h2>Qué tener en cuenta</h2><ul>")
    for t in r.get("limitaciones", []):
        partes.append("<li>{}</li>".format(_e(t)))
    partes.append("</ul><h2>Parámetros</h2>")
    partes.append(_tabla(["Parámetro", "Valor"], parametros))
    partes.append("<h2>Fuentes</h2>")
    partes.append(_tabla(["Dato", "Fuente", "Consulta", "Licencia"], [
        [_e(f["dato"]), _e(f["fuente"]), _e(f.get("fecha", "")), _e(f.get("licencia", ""))]
        for f in r["fuentes"]]))
    partes.append("<p class='nota'>{}</p></body></html>".format(_e(aviso_final)))


def generar_aluvion(r):
    """Ficha de aluvión. `r`: diccionario del resultado (ver proceso.aluvion). Devuelve el HTML completo."""
    p = r["parametros"]
    z = r["zonas"]["modelada"]
    partes = [
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Aluvión: {}</title><style>{}</style>"
        "</head><body>".format(_e(r["comuna"]), ESTILO),
        "<h1>Exposición a aluvión: {}</h1>".format(_e(r["comuna"])),
        "<p class='sub'>Región {} · comuna {} · generada el {} con Atalaya {}</p>".format(
            _e(r["region"]), _e(r["cut"]), _e(r["fecha"]), _e(r["version"])),
    ]
    for aviso in r.get("avisos", []):
        partes.append("<p class='aviso'>{}</p>".format(_e(aviso)))
    partes.append("<h2>1. ¿Dónde puede bajar un aluvión?</h2>")
    partes.append("<p>En el fondo de {} tramos de quebrada que, por el tamaño y la pendiente de su cuenca, pueden "
                  "generar aluviones, y en el terreno que está a {} m o menos sobre ellas.</p>".format(
                      numero(r["quebradas"]), numero(p["hand_m"])))
    partes.append(_tabla(["Zona", "Superficie en la comuna", "Detalle"],
                         [["Zona modelada de aluvión", numero(z["area_ha"], 1) + " ha", _e(z.get("detalle", ""))]]))
    partes.append("<p class='nota'>No hay una fuente oficial de zonas de aluvión a nivel país para comparar.</p>")
    _quien_y_cuanto(r, "de la zona modelada de aluvión", partes)
    _cierre(r, [
        ["Altura máxima sobre la quebrada", numero(p["hand_m"]) + " m"],
        ["Cuenca mínima de una quebrada", numero(p["cuenca_km2"], 2) + " km²"],
        ["Índice de Melton mínimo", numero(p["melton"], 2)],
        ["Pendiente mínima del cauce", numero(p["pendiente_grados"]) + "°"],
        ["Resolución del relieve", numero(r.get("resolucion_m", 30)) + " m"],
        ["Velocidades de marcha", " y ".join(numero(v, 1) for v in p["velocidades"]) + " m/s"],
        ["Minutos disponibles", numero(p["minutos_disponibles"]) if p.get("minutos_disponibles") else "no indicado"],
    ], partes, "Herramienta de análisis preliminar: no reemplaza los estudios de riesgo de los planes reguladores, "
               "los mapas de peligro de SERNAGEOMIN ni las instrucciones de la autoridad.")
    return "".join(partes)


def generar_incendio(r):
    """Ficha de incendio forestal. `r`: diccionario del resultado (ver proceso.incendio). Devuelve el HTML completo."""
    p = r["parametros"]
    z = r["zonas"]["modelada"]
    partes = [
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Incendio forestal: {}</title>"
        "<style>{}</style></head><body>".format(_e(r["comuna"]), ESTILO),
        "<h1>Exposición a incendio forestal: {}</h1>".format(_e(r["comuna"])),
        "<p class='sub'>Región {} · comuna {} · generada el {} con Atalaya {}</p>".format(
            _e(r["region"]), _e(r["cut"]), _e(r["fecha"]), _e(r["version"])),
    ]
    for aviso in r.get("avisos", []):
        partes.append("<p class='aviso'>{}</p>".format(_e(aviso)))
    partes.append("<h2>1. ¿Dónde puede llegar el fuego?</h2>")
    clases = ", ".join("{} {} ha".format(_e(k), numero(v, 1)) for k, v in r.get("clases_ha", {}).items() if v)
    partes.append("<p>En la vegetación que puede quemarse (árboles, matorral y pastizal en manchas de {} ha o más) y "
                  "en el terreno a {} m o menos de ella. En la comuna hay {} ha de esa vegetación{}.</p>".format(
                      numero(p["parche_ha"]), numero(p["ancho_m"]), numero(r.get("vegetacion_ha"), 1),
                      ": " + clases if clases else ""))
    filas = [["Franja de interfaz (total)", numero(z["area_ha"], 1) + " ha", numero(z["totales"]["n_per"])]]
    for t in r.get("tramos", []):
        filas.append(["Distancia a la vegetación: " + _e(t["nombre"]), numero(t["area_ha"], 1) + " ha",
                      numero(t["totales"]["n_per"]) if t.get("totales") else "0"])
    partes.append(_tabla(["Zona", "Superficie en la comuna", "Personas (Censo 2024)"], filas))
    partes.append("<p class='nota'>La franja es modelada: esta versión no la compara con zonas oficiales de interfaz "
                  "urbano-forestal.</p>")
    _quien_y_cuanto(r, "de la franja de interfaz", partes)
    _cierre(r, [
        ["Ancho de la franja", numero(p["ancho_m"]) + " m"],
        ["Mancha mínima de vegetación", numero(p["parche_ha"]) + " ha"],
        ["Vegetación combustible", "árboles, matorral y pastizal (ESA WorldCover)"],
        ["Resolución de la cobertura", numero(r.get("resolucion_m", 10)) + " m"],
        ["Velocidades de marcha", " y ".join(numero(v, 1) for v in p["velocidades"]) + " m/s"],
        ["Minutos disponibles", numero(p["minutos_disponibles"]) if p.get("minutos_disponibles") else "no indicado"],
    ], partes, "Herramienta de análisis preliminar: no reemplaza los planes de protección de CONAF, los estudios de "
               "riesgo de los planes reguladores ni las instrucciones de la autoridad.")
    return "".join(partes)


NOMBRES_AMENAZA = {"tsunami": "Tsunami", "aluvion": "Aluvión", "incendio": "Incendio forestal"}
CUANTAS = {1: "Una amenaza", 2: "Dos amenazas", 3: "Tres amenazas"}


def generar_multiamenaza(r):
    """Ficha de multiamenaza. `r`: diccionario del resultado (ver proceso.multiamenaza). Devuelve el HTML completo."""
    p = r["parametros"]
    partes = [
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Multiamenaza: {}</title>"
        "<style>{}</style></head><body>".format(_e(r["comuna"]), ESTILO),
        "<h1>Exposición a varias amenazas: {}</h1>".format(_e(r["comuna"])),
        "<p class='sub'>Región {} · comuna {} · generada el {} con Atalaya {}</p>".format(
            _e(r["region"]), _e(r["cut"]), _e(r["fecha"]), _e(r["version"])),
    ]
    for aviso in r.get("avisos", []):
        partes.append("<p class='aviso'>{}</p>".format(_e(aviso)))

    # 1. Cada amenaza
    partes.append("<h2>1. ¿Qué amenazas tiene la comuna?</h2>")
    filas = []
    for a, texto in NOMBRES_AMENAZA.items():
        est = r["amenazas"].get(a)
        if not est:
            continue
        if est["aplica"]:
            filas.append([_e(texto), _e(est["zona"]), numero(est["area_ha"], 1) + " ha", numero(est["personas"]),
                          "<a href='{}'>ficha</a>".format(_e(est["ficha"]))])
        else:
            filas.append([_e(texto), "no aplica: " + _e(est["motivo"]), "", "", ""])
    partes.append(_tabla(["Amenaza", "Zona usada", "Superficie en la comuna", "Personas (Censo 2024)", "Detalle"],
                         filas))
    partes.append("<p class='nota'>Cada zona es la misma de la ficha de su amenaza, con los ajustes de esta "
                  "ficha.</p>")

    # 2. Dónde se juntan
    partes.append("<h2>2. ¿Dónde se juntan?</h2>")
    dos_o_mas = sum(t["area_ha"] for n, t in r["por_numero"].items() if int(n) >= 2)
    partes.append("<p class='dato'>{} ha de la comuna tienen al menos una amenaza; {} ha tienen dos o más.</p>"
                  .format(numero(r["area_ha"], 1), numero(dos_o_mas, 1)))
    partes.append(_tabla(["Combinación", "Amenazas", "Superficie en la comuna", "Personas (Censo 2024)"], [
        [_e(cb["nombre"][:1].upper() + cb["nombre"][1:]), numero(cb["n"]), numero(cb["area_ha"], 1) + " ha",
         numero(cb["totales"]["n_per"])] for cb in r["combinaciones"]]))
    partes.append("<p class='nota'>Cada lugar cuenta en una sola combinación: la suma de las filas es la superficie "
                  "con al menos una amenaza. Las amenazas no se ponderan.</p>")

    # 3. A quién
    partes.append("<h2>3. ¿A quién le llega?</h2>")
    partes.append("<p class='dato'>{} de {} personas viven donde hay al menos una amenaza.</p>".format(
        numero(r["personas"]), numero(r["poblacion_comuna"])))
    numeros = sorted({cb["n"] for cb in r["combinaciones"]})
    filas = []
    for v, texto in VARIABLES.items():
        filas.append([_e(texto.capitalize())] + [numero(sum(cb["totales"][v] for cb in r["combinaciones"]
                                                            if cb["n"] == n)) for n in numeros])
    partes.append(_tabla(["Censo 2024"] + [CUANTAS[n] for n in numeros], filas))
    partes.append("<p class='nota'>Una manzana partida entre combinaciones reparte su población según sus edificios "
                  "(o su área, si no tiene edificios registrados).</p>")

    # 4. Tiempo
    partes.append("<h2>4. ¿Y el tiempo para salir?</h2>")
    partes.append("<p>Esta ficha no lo calcula: cada amenaza obliga a salir en otra dirección (del tsunami hacia "
                  "arriba, del aluvión fuera del fondo de la quebrada, del incendio lejos de la vegetación). El "
                  "tiempo para salir caminando de cada zona está en la ficha de su amenaza.</p>")

    _cierre(r, [
        ["Tsunami: cota de la zona modelada", numero(p["cota_m"]) + " m"],
        ["Tsunami: distancia máxima a la costa", numero(p["tope_m"]) + " m" if p.get("tope_m") else "sin tope"],
        ["Aluvión: altura máxima sobre la quebrada", numero(p["hand_m"]) + " m"],
        ["Aluvión: cuenca mínima", numero(p["cuenca_km2"], 2) + " km²"],
        ["Aluvión: índice de Melton mínimo", numero(p["melton"], 2)],
        ["Incendio: ancho de la franja", numero(p["ancho_m"]) + " m"],
        ["Incendio: mancha mínima de vegetación", numero(p["parche_ha"]) + " ha"],
        ["Velocidades de marcha (fichas de cada amenaza)", " y ".join(numero(v, 1) for v in p["velocidades"]) + " m/s"],
    ], partes, "Herramienta de análisis preliminar: no reemplaza los estudios oficiales de cada amenaza ni las "
               "instrucciones de la autoridad.")
    return "".join(partes)
