"""Red de calles para caminar y distancia por la red hasta salir de la zona.

La red se arma con las líneas de OpenStreetMap: dos tramos se unen si comparten un vértice (OSM comparte los
nodos en los cruces). La distancia de cada nodo a la salida se calcula con Dijkstra desde todos los nodos que
están fuera de la zona a la vez.
"""

import heapq
import math

from . import geo


class Red:
    def __init__(self, lineas, tolerancia=0.01):
        """`lineas`: secuencias de (x, y) en un sistema métrico. `tolerancia`: metros para unir vértices."""
        self.tol = float(tolerancia)
        self.nodos = []
        self.claves = {}
        self.vecinos = []
        for linea in lineas:
            anterior = None
            for x, y in linea:
                actual = self._nodo(x, y)
                if anterior is not None and anterior != actual:
                    ax, ay = self.nodos[anterior]
                    d = math.hypot(x - ax, y - ay)
                    self.vecinos[anterior].append((actual, d))
                    self.vecinos[actual].append((anterior, d))
                anterior = actual
        self.indice = geo.Indice(200.0)
        for i, (x, y) in enumerate(self.nodos):
            self.indice.agregar(i, (x, x, y, y))

    def _nodo(self, x, y):
        clave = (round(x / self.tol), round(y / self.tol))
        i = self.claves.get(clave)
        if i is None:
            i = len(self.nodos)
            self.claves[clave] = i
            self.nodos.append((x, y))
            self.vecinos.append([])
        return i

    def __len__(self):
        return len(self.nodos)

    def distancias(self, origenes):
        """Distancia por la red desde el origen más cercano a cada nodo (inf si no hay camino)."""
        dist = [math.inf] * len(self.nodos)
        cola = []
        for o in origenes:
            dist[o] = 0.0
            cola.append((0.0, o))
        heapq.heapify(cola)
        while cola:
            d, i = heapq.heappop(cola)
            if d > dist[i]:
                continue
            for j, w in self.vecinos[i]:
                nd = d + w
                if nd < dist[j]:
                    dist[j] = nd
                    heapq.heappush(cola, (nd, j))
        return dist

    def cercano(self, x, y, radio_max=2000.0):
        """(nodo más cercano, distancia en línea recta) o (None, None) si no hay ninguno a `radio_max`."""
        radio = 50.0
        while radio <= radio_max:
            mejor, dmin = None, math.inf
            for i in self.indice.buscar((x - radio, x + radio, y - radio, y + radio)):
                nx, ny = self.nodos[i]
                d = math.hypot(nx - x, ny - y)
                if d < dmin:
                    mejor, dmin = i, d
            if mejor is not None and dmin <= radio:
                return mejor, dmin
            radio *= 2
        return None, None


def distancia_a_salida(red, dentro_de_zona):
    """Distancia por la red de cada nodo al nodo más cercano que está fuera de la zona.

    `dentro_de_zona(x, y)` → bool. Devuelve (lista de distancias, cantidad de nodos fuera de la zona).
    """
    salidas = [i for i, (x, y) in enumerate(red.nodos) if not dentro_de_zona(x, y)]
    return red.distancias(salidas), len(salidas)


def minutos(distancia_m, velocidad_ms):
    if distancia_m is None or math.isinf(distancia_m) or velocidad_ms <= 0:
        return None
    return distancia_m / velocidad_ms / 60.0
