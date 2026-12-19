"""Zona de aluvión modelada con el relieve: quebradas aluvionales y altura sobre su cauce (HAND).

Método:

1. Un recorrido priority-flood (Barnes et al. 2014) parte de los bordes y del mar y avanza siempre por la celda más
   baja que tenga pendiente. Así ordena todas las celdas de aguas abajo hacia aguas arriba, y cada celda drena a la
   celda desde la que se la alcanzó. Las hondonadas del relieve se cruzan sin rellenarlas a mano.
2. Acumulación: área de la cuenca y elevación máxima aguas arriba de cada celda.
3. Quebrada aluvional: cauce con cuenca de `cuenca_km2` o más, índice de Melton (desnivel de la cuenca / raíz de su
   área) de `melton` o más y pendiente del cauce de `pendiente_grados` o más. Sigue aguas abajo mientras el cauce
   conserve esa pendiente: donde baja, el aluvión se detiene, y aguas abajo de ese punto no vuelve a empezar (un
   desnivel suelto del relieve en el llano, como un paso sobre nivel, no crea una quebrada nueva).
4. Zona: terreno a `hand_m` metros o menos sobre la quebrada aluvional más cercana en línea recta, hasta
   `RADIO_M` de ella (HAND). Se mide en línea recta y no por el camino del agua: en una quebrada empinada el camino
   del agua llega al cauce más abajo y suma su caída, y en un cono de deyección el agua se aleja del cauce. Si dos
   tramos de quebrada quedan a la misma distancia, se usa el promedio de su elevación. El terreno que está más de
   `hand_m` bajo la quebrada cercana no se cuenta: es otro valle o el llano más allá de donde se detiene.

Solo usa numpy: los recorridos van en listas de Python, que para ~1 millón de celdas toman segundos.
"""

import heapq
import math

import numpy as np

from .tsunami import mascara_mar

PARAMETROS = {"hand_m": 5.0, "cuenca_km2": 0.1, "melton": 0.3, "pendiente_grados": 2.0}
TRAMO = 5  # celdas aguas abajo sobre las que se mide la pendiente del cauce (~150 m a 30 m)
RADIO_M = 300.0  # distancia máxima a la quebrada para medir la altura sobre ella


def recorrer(elevacion, valido):
    """Priority-flood sobre las celdas válidas.

    Devuelve `orden` (índices planos, de aguas abajo hacia aguas arriba) y `receptor` (índice plano de la celda a la
    que drena cada una; -1 si sale por el borde o al mar, o si no es válida).
    """
    filas, cols = elevacion.shape
    ancho = cols + 2
    v = np.zeros((filas + 2, ancho), dtype=bool)
    v[1:-1, 1:-1] = valido
    z = np.zeros((filas + 2, ancho), dtype=np.float64)
    z[1:-1, 1:-1] = np.where(valido, elevacion, 0.0)
    # semillas: celdas válidas que tocan una no válida (borde, mar o sin dato)
    borde = np.zeros_like(v)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                vecino = np.roll(np.roll(~v, dy, axis=0), dx, axis=1)
                borde |= vecino
    semillas = np.flatnonzero(v & borde)

    zf = z.ravel().tolist()
    hecho = (~v).ravel().tolist()
    receptor = [-1] * len(zf)
    saltos = (-ancho - 1, -ancho, -ancho + 1, -1, 1, ancho - 1, ancho, ancho + 1)
    cola = []
    contador = 0
    for s in semillas.tolist():
        hecho[s] = True
        cola.append((zf[s], contador, s))
        contador += 1
    heapq.heapify(cola)
    orden = []
    sacar, poner = heapq.heappop, heapq.heappush
    while cola:
        zc, _n, c = sacar(cola)
        orden.append(c)
        for salto in saltos:
            n = c + salto
            if hecho[n]:
                continue
            hecho[n] = True
            receptor[n] = c
            zn = zf[n]
            contador += 1
            poner(cola, (zn if zn > zc else zc, contador, n))

    def sin_borde(indices):
        indices = np.asarray(indices, dtype=np.int64)
        fila, col = np.divmod(indices, ancho)
        return (fila - 1) * cols + (col - 1)

    orden_np = sin_borde(orden)
    rec_pad = np.asarray(receptor, dtype=np.int64)
    rec = np.full(filas * cols, -1, dtype=np.int64)
    dentro = np.flatnonzero(v.ravel())
    con_receptor = rec_pad[dentro] >= 0
    rec[sin_borde(dentro[con_receptor])] = sin_borde(rec_pad[dentro[con_receptor]])
    return orden_np, rec


def acumular(orden, receptor, elevacion):
    """Número de celdas de la cuenca y elevación máxima aguas arriba de cada celda (incluida ella misma)."""
    celdas = [1.0] * receptor.size
    maximo = elevacion.ravel().tolist()
    rec = receptor.tolist()
    for c in reversed(orden.tolist()):
        r = rec[c]
        if r >= 0:
            celdas[r] += celdas[c]
            if maximo[c] > maximo[r]:
                maximo[r] = maximo[c]
    return np.asarray(celdas), np.asarray(maximo)


def pendiente_cauce(receptor, elevacion, lado, tramo=TRAMO):
    """Pendiente (grados) entre cada celda y la que está `tramo` pasos aguas abajo, medida por el camino del agua."""
    n = receptor.size
    cols = elevacion.shape[1]
    z = elevacion.ravel()
    actual = np.arange(n)
    largo = np.zeros(n)
    for _ in range(tramo):
        siguiente = receptor[actual]
        sigue = siguiente >= 0
        fila_a, col_a = np.divmod(actual, cols)
        fila_s, col_s = np.divmod(np.where(sigue, siguiente, actual), cols)
        paso = lado * np.hypot(fila_s - fila_a, col_s - col_a)
        largo += np.where(sigue, paso, 0.0)
        actual = np.where(sigue, siguiente, actual)
    desnivel = z - z[actual]
    with np.errstate(invalid="ignore", divide="ignore"):
        grados = np.degrees(np.arctan2(desnivel, largo))
    return np.where(largo > 0, grados, 0.0)


def altura_sobre_quebrada(elevacion, activa, lado, radio_m=RADIO_M):
    """Altura de cada celda sobre la quebrada aluvional más cercana en línea recta (inf si no hay a `radio_m`)."""
    filas, cols = elevacion.shape
    radio = max(1, int(radio_m // lado))
    z_q = np.full((filas + 2 * radio, cols + 2 * radio), np.nan)
    z_q[radio:radio + filas, radio:radio + cols] = np.where(activa, elevacion, np.nan)
    mejor = np.full(elevacion.shape, np.inf)
    suma = np.zeros(elevacion.shape)
    cuenta = np.zeros(elevacion.shape)
    desplazamientos = sorted((dy * dy + dx * dx, dy, dx) for dy in range(-radio, radio + 1)
                             for dx in range(-radio, radio + 1) if dy * dy + dx * dx <= radio * radio)
    for d2, dy, dx in desplazamientos:
        vecina = z_q[radio + dy:radio + dy + filas, radio + dx:radio + dx + cols]
        hay = ~np.isnan(vecina)
        nueva = hay & (d2 < mejor)
        empate = hay & (d2 == mejor)
        mejor[nueva] = d2
        suma[nueva] = vecina[nueva]
        cuenta[nueva] = 1
        suma[empate] += vecina[empate]
        cuenta[empate] += 1
    with np.errstate(invalid="ignore", divide="ignore"):
        referencia = suma / cuenta
    return np.where(cuenta > 0, elevacion - referencia, np.inf)


def zona_modelada(elevacion, geotransform, nodata=None, parametros=None):
    """Máscara booleana de la zona de aluvión, máscara de las quebradas aluvionales y un resumen.

    `geotransform` debe ser de un sistema métrico (UTM) con celdas cuadradas.
    """
    p = dict(PARAMETROS)
    p.update(parametros or {})
    elevacion = np.asarray(elevacion, dtype=np.float64)
    valido = ~mascara_mar(elevacion, nodata)
    forma = elevacion.shape
    lado = abs(geotransform[1])
    celda_m2 = abs(geotransform[1] * geotransform[5])
    info = {"resolucion_m": lado, "parametros": p}
    if not valido.any():
        vacio = np.zeros(forma, dtype=bool)
        return vacio, vacio, dict(info, area_ha=0.0, quebradas_km=0.0, celdas=None)

    orden, rec = recorrer(elevacion, valido)
    celdas, maximo = acumular(orden, rec, np.where(valido, elevacion, -np.inf))
    z = elevacion.ravel()
    area_m2 = celdas * celda_m2
    with np.errstate(invalid="ignore", divide="ignore"):
        melton = (maximo - z) / np.sqrt(area_m2)
    pendiente = pendiente_cauce(rec, np.where(valido, elevacion, 0.0), lado)
    v = valido.ravel()
    cauce = v & (area_m2 >= p["cuenca_km2"] * 1e6)
    empinado = pendiente >= p["pendiente_grados"]

    # quebradas aluvionales: nacen donde cumplen Melton y pendiente y siguen aguas abajo mientras haya pendiente;
    # aguas abajo de donde se detienen no vuelven a nacer. El orden inverso del recorrido visita cada celda después
    # de todas las que drenan a ella.
    activa = (cauce & empinado & (melton >= p["melton"])).tolist()
    sigue = (cauce & empinado).tolist()
    detenida = [False] * rec.size
    lista_rec = rec.tolist()
    for c in reversed(orden.tolist()):
        r = lista_rec[c]
        if detenida[c]:
            activa[c] = False
            if r >= 0:
                detenida[r] = True
        elif activa[c] and r >= 0:
            if sigue[r]:
                activa[r] = True
            else:
                detenida[r] = True

    activa = np.asarray(activa)
    hand = altura_sobre_quebrada(elevacion, activa.reshape(forma), lado).ravel()
    zona = v & (np.abs(hand) <= p["hand_m"])

    fila_a, col_a = np.divmod(np.flatnonzero(activa), forma[1])
    destino = rec[activa]
    fila_d, col_d = np.divmod(np.where(destino >= 0, destino, np.flatnonzero(activa)), forma[1])
    km = float(np.hypot(fila_d - fila_a, col_d - col_a).sum() * lado / 1000.0)
    info.update({
        "area_ha": float(zona.sum() * celda_m2 / 10000.0),
        "quebradas_km": km,
        "celdas": {"receptor": rec, "activa": activa, "area_m2": area_m2, "melton": melton},
    })
    return zona.reshape(forma), activa.reshape(forma), info


def lineas_quebradas(info, geotransform, forma):
    """Quebradas aluvionales como líneas: una por tramo entre una cabecera o confluencia y la siguiente.

    Devuelve [(lista de (x, y), atributos)], con la cuenca y el índice de Melton al final de cada tramo.
    """
    celdas = info.get("celdas")
    if not celdas:
        return []
    rec, activa = celdas["receptor"], celdas["activa"]
    cols = forma[1]
    indices = np.flatnonzero(activa)
    donantes = np.zeros(rec.size, dtype=np.int64)
    destino = rec[indices]
    np.add.at(donantes, destino[(destino >= 0) & activa[np.where(destino >= 0, destino, 0)]], 1)
    activa_l = activa.tolist()
    rec_l = rec.tolist()
    visto = [False] * rec.size
    # cabeceras: sin donante activo; confluencias: dos o más donantes (allí empieza un tramo nuevo)
    inicios = [c for c in indices.tolist() if donantes[c] == 0] + \
        [c for c in indices.tolist() if donantes[c] >= 2]

    def punto(c):
        fila, col = divmod(c, cols)
        return (geotransform[0] + (col + 0.5) * geotransform[1], geotransform[3] + (fila + 0.5) * geotransform[5])

    lineas = []
    for inicio in inicios:
        if visto[inicio] and donantes[inicio] < 2:
            continue
        visto[inicio] = True
        camino = [inicio]
        c = inicio
        while True:
            r = rec_l[c]
            if r < 0:
                break
            camino.append(r)
            if not activa_l[r] or visto[r] or donantes[r] >= 2:
                break
            visto[r] = True
            c = r
        if len(camino) < 2:
            continue
        final = camino[-1] if activa_l[camino[-1]] else camino[-2]
        melton = float(celdas["melton"][final])
        lineas.append(([punto(c) for c in camino], {
            "cuenca_km2": round(float(celdas["area_m2"][final]) / 1e6, 3),
            "melton": round(melton, 3) if math.isfinite(melton) else None,
        }))
    return lineas
