"""Población expuesta: cuánto de cada manzana (o entidad rural) del Censo 2024 queda dentro de una zona.

- Manzana entera dentro: cuenta completa. Entera fuera: no cuenta.
- Manzana partida: se reparte según los edificios. La fracción es la superficie construida de los edificios cuyo
  centro queda dentro de la zona, dividida por la superficie construida de todos los edificios de la manzana.
  Si la manzana no tiene edificios registrados, se reparte según el área.
"""

from . import geo

# Variables del Censo 2024 (nombres del INE) y cómo se dicen en la ficha.
VARIABLES = {
    "n_per": "personas",
    "n_edad_60_mas": "personas de 60 años o más",
    "n_edad_0_5": "niñas y niños de 0 a 5 años",
    "n_dificultad_mover": "personas con dificultad para moverse",
    "n_vp": "viviendas particulares",
}


class Edificios:
    """Huellas de edificios (en el mismo SRS métrico que las manzanas), indexadas por su centro."""

    def __init__(self, celda=100.0):
        self.indice = geo.Indice(celda)

    def agregar(self, geom):
        area = geom.GetArea()
        if area <= 0:
            return
        c = geom.Centroid()
        x, y = c.GetX(), c.GetY()
        self.indice.agregar((x, y, area, c), (x, x, y, y))

    def en(self, geom):
        """Edificios cuyo centro cae dentro de `geom`."""
        minx, maxx, miny, maxy = geom.GetEnvelope()
        for x, y, area, punto in self.indice.buscar((minx, maxx, miny, maxy)):
            if geom.Contains(punto):
                yield x, y, area, punto

    def __len__(self):
        return len(self.indice)


def fraccion(manzana, zona, edificios=None):
    """(fracción expuesta entre 0 y 1, método usado)."""
    if manzana is None or manzana.IsEmpty() or zona is None or zona.IsEmpty():
        return 0.0, "fuera"
    if not manzana.Intersects(zona):
        return 0.0, "fuera"
    if zona.Contains(manzana):
        return 1.0, "dentro"
    if edificios is not None and len(edificios):
        total = dentro = 0.0
        for _x, _y, area, punto in edificios.en(manzana):
            total += area
            if zona.Contains(punto):
                dentro += area
        if total > 0:
            return dentro / total, "edificios"
    inter = manzana.Intersection(zona)
    area = manzana.GetArea()
    if inter is None or area <= 0:
        return 0.0, "fuera"
    return min(1.0, inter.GetArea() / area), "area"


def exponer(manzanas, zona, edificios=None):
    """Cruza las manzanas con la zona.

    `manzanas`: lista de dict con "geom" (ogr, métrico) y las variables de VARIABLES (None = sin dato).
    Devuelve (lista por manzana con "fraccion", "metodo" y "exp_<variable>", totales por variable).
    """
    totales = {v: 0.0 for v in VARIABLES}
    totales["manzanas_expuestas"] = 0
    totales["metodos"] = {"dentro": 0, "edificios": 0, "area": 0}
    filas = []
    for m in manzanas:
        f, metodo = fraccion(m["geom"], zona, edificios)
        fila = {"fraccion": f, "metodo": metodo}
        for v in VARIABLES:
            valor = m.get(v)
            fila["exp_" + v] = None if valor is None else valor * f
            if valor is not None:
                totales[v] += valor * f
        if f > 0:
            totales["manzanas_expuestas"] += 1
            totales["metodos"][metodo] += 1
        filas.append(fila)
    return filas, totales
