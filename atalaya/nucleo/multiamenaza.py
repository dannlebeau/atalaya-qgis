"""Multiamenaza: cuántas y cuáles amenazas se juntan en cada lugar.

No es un modelo nuevo ni pondera: superpone las zonas de cada amenaza (las mismas de sus fichas) y parte el
territorio en combinaciones ("tsunami", "tsunami + incendio forestal", ...), cada una sin solaparse con otra.
"""

from . import geo

# Orden fijo en que se nombran las amenazas.
ORDEN = ("tsunami", "aluvion", "incendio")
NOMBRES = {"tsunami": "tsunami", "aluvion": "aluvión", "incendio": "incendio forestal"}
AREA_MINIMA_M2 = 1.0  # los restos menores que esto (bordes de polígonos de fuentes distintas) no cuentan


def nombre(combinacion):
    """('tsunami', 'incendio') -> 'tsunami + incendio forestal', en el orden de ORDEN."""
    return " + ".join(NOMBRES[a] for a in ORDEN if a in combinacion)


def _vacia(g):
    """Sin superficie: vacía, solo bordes que se tocan (líneas o puntos) o un resto mínimo."""
    return g is None or g.IsEmpty() or g.GetDimension() < 2 or g.GetArea() < AREA_MINIMA_M2


def combinaciones(zonas):
    """Parte las zonas en combinaciones que no se solapan.

    `zonas`: amenaza → geometría (ogr, métrica) o None si no aplica. Devuelve una lista de (tupla de amenazas en
    el orden de ORDEN, geometría), ordenada de más a menos amenazas y luego por ORDEN.
    """
    piezas = []  # (amenazas, geometría)
    union = None
    for a in ORDEN:
        g = zonas.get(a)
        if _vacia(g):
            continue
        g = geo.valida(g)
        nuevas = []
        for amenazas, pieza in piezas:
            if pieza.Intersects(g):
                comun = geo.valida(pieza.Intersection(g))
                resto = geo.valida(pieza.Difference(g))
                if not _vacia(comun):
                    nuevas.append((amenazas + (a,), comun))
                if not _vacia(resto):
                    nuevas.append((amenazas, resto))
            else:
                nuevas.append((amenazas, pieza))
        sola = geo.valida(g.Difference(union)) if union is not None else g
        if not _vacia(sola):
            nuevas.append(((a,), sola))
        piezas = nuevas
        union = g.Clone() if union is None else geo.valida(union.Union(g))
    return sorted(piezas, key=lambda p: (-len(p[0]), [ORDEN.index(a) for a in p[0]]))


def por_manzana(filas_por_combinacion):
    """Amenazas que tocan cada manzana.

    `filas_por_combinacion`: lista de (amenazas, filas de poblacion.exponer). Devuelve, por índice de manzana, la
    tupla de amenazas (en el orden de ORDEN) y las personas expuestas sumando todas las combinaciones.
    """
    tocan = {}
    personas = {}
    for amenazas, filas in filas_por_combinacion:
        for i, fila in enumerate(filas):
            if fila["fraccion"] <= 0:
                continue
            tocan.setdefault(i, set()).update(amenazas)
            personas[i] = personas.get(i, 0.0) + (fila["exp_n_per"] or 0.0)
    return {i: (tuple(a for a in ORDEN if a in s), personas[i]) for i, s in tocan.items()}
