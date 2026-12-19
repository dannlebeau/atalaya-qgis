"""Carga los resultados en el proyecto, en un grupo propio y con estilos legibles."""

from qgis.core import (
    QgsCategorizedSymbolRenderer, QgsFillSymbol, QgsGraduatedSymbolRenderer, QgsLineSymbol, QgsMarkerSymbol,
    QgsProject, QgsRendererCategory, QgsRendererRange, QgsVectorLayer,
)

# capa del GeoPackage → (nombre en el panel, estilo)
CAPAS = [
    ("quebradas_aluvion", "Quebradas aluvionales", "quebradas"),
    ("puntos_encuentro_senapred", "Puntos de encuentro (SENAPRED)", "puntos"),
    ("manzanas_expuestas", "Tiempo para salir caminando de la zona (1,0 m/s)", "minutos"),
    ("manzanas_multiamenaza", "Manzanas por número de amenazas", "numero"),
    ("inundacion_shoa", "Inundación (cartas SHOA)", "shoa"),
    ("area_evacuacion_senapred", "Área de evacuación (SENAPRED)", "senapred"),
    ("zona_modelada", "Zona modelada por cota", "modelada"),
    ("zona_aluvion", "Zona de aluvión (modelada)", "aluvion"),
    ("zona_incendio", "Franja de interfaz (incendio)", "incendio"),
    ("vegetacion_combustible", "Vegetación combustible", "vegetacion"),
    ("zona_multiamenaza", "Amenazas que se juntan", "multiamenaza"),
    ("limite_comunal", "Límite comunal", "limite"),
]

BANDAS_MINUTOS = [(0, 5, "#1a9850", "0 a 5 min"), (5, 10, "#91cf60", "5 a 10 min"), (10, 15, "#fee08b", "10 a 15 min"),
                  (15, 20, "#fc8d59", "15 a 20 min"), (20, 30, "#e34a33", "20 a 30 min"),
                  (30, 100000, "#99000d", "30 min o más")]


# Una amenaza en tonos claros que dicen cuál es; dos en naranjos; tres en rojo oscuro.
COLORES_COMBINACION = {
    "tsunami": "158,202,225,140", "aluvión": "223,194,125,150", "incendio forestal": "254,227,145,160",
    "tsunami + aluvión": "253,174,107,170", "tsunami + incendio forestal": "253,141,60,170",
    "aluvión + incendio forestal": "241,105,19,170", "tsunami + aluvión + incendio forestal": "165,15,21,190",
}
NUMERO_AMENAZAS = [(1, "#fee391", "Una amenaza"), (2, "#fd8d3c", "Dos amenazas"), (3, "#a50f15", "Tres amenazas")]


def _estilo(capa, estilo, velocidad=1.0):
    if estilo == "limite":
        capa.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"style": "no", "outline_color": "#222222", "outline_width": "0.6"}))
    elif estilo == "senapred":
        capa.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "245,130,32,70", "outline_color": "#c25e00", "outline_width": "0.5"}))
    elif estilo == "shoa":
        capa.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "33,102,172,90", "outline_color": "#2166ac", "outline_width": "0.4"}))
    elif estilo == "modelada":
        capa.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"style": "b_diagonal", "color": "#5e3c99", "outline_color": "#5e3c99", "outline_width": "0.3"}))
    elif estilo == "aluvion":
        capa.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "166,97,26,90", "outline_color": "#7f4a12", "outline_width": "0.3"}))
    elif estilo == "incendio":
        categorias = []
        for (_desde, nombre), color in zip(_tramos(capa), ("189,0,38,150", "240,59,32,120", "253,141,60,90")):
            simbolo = QgsFillSymbol.createSimple({"color": color, "outline_color": "#7f2704", "outline_width": "0.2"})
            categorias.append(QgsRendererCategory(nombre, simbolo, nombre))
        if categorias:
            capa.setRenderer(QgsCategorizedSymbolRenderer("tramo", categorias))
    elif estilo == "multiamenaza":
        categorias = []
        for n, combinacion in _combinaciones(capa):
            simbolo = QgsFillSymbol.createSimple({"color": COLORES_COMBINACION.get(combinacion, "#bdbdbd"),
                                                  "outline_color": "#555555", "outline_width": "0.2"})
            categorias.append(QgsRendererCategory(combinacion, simbolo, "{} ({})".format(
                combinacion[:1].upper() + combinacion[1:], n)))
        if categorias:
            capa.setRenderer(QgsCategorizedSymbolRenderer("combinacion", categorias))
    elif estilo == "numero":
        categorias = []
        presentes = {f["n_amenazas"] for f in capa.getFeatures()}
        for n, color, texto in (t for t in NUMERO_AMENAZAS if t[0] in presentes):
            simbolo = QgsFillSymbol.createSimple({"color": color, "outline_color": "#ffffff", "outline_width": "0.1"})
            categorias.append(QgsRendererCategory(n, simbolo, texto))
        capa.setRenderer(QgsCategorizedSymbolRenderer("n_amenazas", categorias))
    elif estilo == "vegetacion":
        capa.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"style": "dense6", "color": "#31a354", "outline_color": "#31a354", "outline_width": "0.2"}))
    elif estilo == "quebradas":
        capa.renderer().setSymbol(QgsLineSymbol.createSimple({"color": "#2b6cb0", "width": "0.5"}))
    elif estilo == "puntos":
        capa.renderer().setSymbol(QgsMarkerSymbol.createSimple(
            {"name": "circle", "color": "#00a651", "outline_color": "#ffffff", "size": "3"}))
    elif estilo == "minutos":
        campo = campo_minutos(velocidad)
        if capa.fields().indexOf(campo) < 0:
            capa.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "#fdae61", "outline_color": "#ffffff"}))
            capa.triggerRepaint()
            return
        rangos = []
        for desde, hasta, color, etiqueta in BANDAS_MINUTOS:
            simbolo = QgsFillSymbol.createSimple({"color": color, "outline_color": "#ffffff", "outline_width": "0.1"})
            rangos.append(QgsRendererRange(desde, hasta, simbolo, etiqueta))
        capa.setRenderer(QgsGraduatedSymbolRenderer(campo, rangos))
    capa.triggerRepaint()


def _tramos(capa):
    """(desde, nombre) de cada tramo de la franja, del más cercano a la vegetación al más lejano."""
    return sorted({(f["desde_m"], f["tramo"]) for f in capa.getFeatures()})


def _combinaciones(capa):
    """(número de amenazas, combinación) de cada área, de más a menos amenazas."""
    return sorted({(f["n_amenazas"], f["combinacion"]) for f in capa.getFeatures()}, key=lambda t: (-t[0], t[1]))


def campo_minutos(velocidad):
    return "minutos_{}".format(str(float(velocidad)).replace(".", "_"))


NOMBRES = [nombre for nombre, _etiqueta, _estilo in CAPAS]
PROPIEDAD = "atalaya/gpkg"  # marca el grupo con el GeoPackage del que salen sus capas


def etiqueta(nombre, velocidad=1.0):
    if nombre == "manzanas_expuestas":
        return "Tiempo para salir caminando de la zona ({} m/s)".format(str(float(velocidad)).replace(".", ","))
    return next(e for n, e, _s in CAPAS if n == nombre)


def crear(ruta_gpkg, nombre, velocidad=1.0):
    """Capa del GeoPackage con su estilo, sin agregarla al proyecto. None si el GeoPackage no la tiene."""
    capa = QgsVectorLayer("{}|layername={}".format(ruta_gpkg, nombre), etiqueta(nombre, velocidad), "ogr")
    if not capa.isValid():
        return None
    _estilo(capa, {n: est for n, _e, est in CAPAS}[nombre], velocidad)
    return capa


def grupo_de(ruta_gpkg, titulo):
    """Grupo del resultado en el panel de capas: el que ya existe para ese GeoPackage o uno nuevo arriba."""
    raiz = QgsProject.instance().layerTreeRoot()
    for grupo in raiz.findGroups(True):
        if grupo.customProperty(PROPIEDAD) == ruta_gpkg:
            return grupo
    grupo = raiz.insertGroup(0, titulo)
    grupo.setCustomProperty(PROPIEDAD, ruta_gpkg)
    return grupo


def cargar_capa(ruta_gpkg, nombre, titulo, velocidad=1.0):
    """Agrega una capa al grupo del resultado, en el orden de CAPAS. Si ya está, devuelve la que hay."""
    proyecto = QgsProject.instance()
    grupo = grupo_de(ruta_gpkg, titulo)
    posicion = 0
    for nodo in grupo.findLayers():
        capa = nodo.layer()
        otra = capa.source().rsplit("layername=", 1)[-1] if capa is not None else None
        if otra == nombre:
            return capa
        if otra in NOMBRES and NOMBRES.index(otra) < NOMBRES.index(nombre):
            posicion += 1
    capa = crear(ruta_gpkg, nombre, velocidad)
    if capa is None:
        return None
    proyecto.addMapLayer(capa, False)
    grupo.insertLayer(posicion, capa)
    return capa


def cargar(ruta_gpkg, titulo, velocidad=1.0):
    """Agrega al grupo las capas que existan en el GeoPackage. Devuelve las capas, de arriba hacia abajo."""
    cargadas = []
    for nombre in NOMBRES:
        capa = cargar_capa(ruta_gpkg, nombre, titulo, velocidad)
        if capa is not None:
            cargadas.append(capa)
    return cargadas
