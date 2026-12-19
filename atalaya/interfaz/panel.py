"""Panel lateral de Atalaya: eliges la comuna y cargas cada resultado con doble clic o arrastrándolo al mapa.

Si el resultado todavía no existe, se calcula en segundo plano (una vez por comuna y ajustes) y después se carga
solo lo que se pidió.
"""

import datetime
import json
import os
import re
import unicodedata

from qgis.core import QgsApplication, QgsMimeDataUtils, QgsProject, QgsSettings
from qgis.gui import QgsCollapsibleGroupBox, QgsCustomDropHandler
from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QCompleter, QDockWidget, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from .. import datos, version
from ..nucleo.ficha import nombre_propio
from . import capas

CLAVE = "atalaya/"
PROVEEDOR = "atalaya"  # proveedor de las URI que se arrastran desde el panel
PERFIL_AUTOR = "https://dannlebeau.github.io/ownroute.github.io/"
PERFIL_EMPRESA = "https://www.geopolis.cl"
ANIO_VERSION = 2026  # año de la versión actual, para la cita; una prueba lo compara con CHANGELOG.md
ROL = Qt.ItemDataRole.UserRole

# Elementos de tsunami en el árbol: (objetivo, texto, ayuda). El objetivo es una capa del GeoPackage o un archivo.
TSUNAMI = [
    ("area_evacuacion_senapred", "Área de evacuación (SENAPRED)",
     "La zona oficial donde SENAPRED la publica."),
    ("inundacion_shoa", "Inundación (cartas SHOA)", "Las cartas de inundación del SHOA, para comparar."),
    ("zona_modelada", "Zona modelada por cota", "Terreno bajo la cota y conectado con el mar (Copernicus)."),
    ("manzanas_expuestas", "Tiempo para salir caminando",
     ("Cada manzana del Censo 2024 dentro de la zona, pintada según los minutos que toma salir de ella "
      "caminando por las calles a paso normal (1,0 m/s).")),
    ("puntos_encuentro_senapred", "Puntos de encuentro (SENAPRED)", "Donde SENAPRED los publica."),
    ("limite_comunal", "Límite comunal", "INE, Censo 2024."),
    ("mapa", "Mapa para imprimir (PDF)", "Lámina A4 con la zona, los minutos, la leyenda y las fuentes."),
]
ALUVION = [
    ("zona_aluvion", "Zona de aluvión (modelada)",
     "Fondo de las quebradas que por su cuenca y su pendiente pueden generar aluviones, y el terreno a pocos metros "
     "sobre ellas (Copernicus)."),
    ("quebradas_aluvion", "Quebradas aluvionales", "Cauces con cuenca e índice de Melton sobre los umbrales."),
    ("manzanas_expuestas", "Tiempo para salir caminando",
     "Cada manzana del Censo 2024 dentro de la zona, pintada según los minutos que toma salir de ella caminando "
     "por las calles a paso normal (1,0 m/s)."),
    ("limite_comunal", "Límite comunal", "INE, Censo 2024."),
    ("mapa", "Mapa para imprimir (PDF)", "Lámina A4 con la zona, los minutos, la leyenda y las fuentes."),
]
INCENDIO = [
    ("zona_incendio", "Franja de interfaz",
     "La vegetación que puede quemarse y el terreno cercano a ella, por tramos de distancia (ESA WorldCover)."),
    ("vegetacion_combustible", "Vegetación combustible", "Árboles, matorral y pastizal en manchas sobre el mínimo."),
    ("manzanas_expuestas", "Tiempo para salir caminando",
     "Cada manzana del Censo 2024 dentro de la franja, pintada según los minutos que toma salir de ella caminando "
     "por las calles a paso normal (1,0 m/s)."),
    ("limite_comunal", "Límite comunal", "INE, Censo 2024."),
    ("mapa", "Mapa para imprimir (PDF)", "Lámina A4 con la franja, los minutos, la leyenda y las fuentes."),
]
MULTIAMENAZA = [
    ("zona_multiamenaza", "Amenazas que se juntan",
     "Cada lugar según cuántas y cuáles amenazas lo alcanzan (tsunami, aluvión e incendio forestal), con las zonas "
     "de sus fichas. Sin pesos."),
    ("manzanas_multiamenaza", "Manzanas por número de amenazas",
     "Cada manzana del Censo 2024, partida según cuántas amenazas alcanzan cada parte."),
    ("limite_comunal", "Límite comunal", "INE, Censo 2024."),
    ("mapa", "Mapa para imprimir (PDF)", "Lámina A4 con las amenazas que se juntan, la leyenda y las fuentes."),
]
# amenaza → (texto en el árbol, elementos, título del mapa)
AMENAZAS = {
    "tsunami": ("Tsunami", TSUNAMI, "Exposición a tsunami"),
    "aluvion": ("Aluvión", ALUVION, "Exposición a aluvión"),
    "incendio": ("Incendio forestal", INCENDIO, "Exposición a incendio forestal"),
    "multiamenaza": ("Multiamenaza", MULTIAMENAZA, "Exposición a varias amenazas"),
}
SIMPLES = ("tsunami", "aluvion", "incendio")  # las que calcula multiamenaza
PROXIMAMENTE = []
SOLO_SENAPRED = {"area_evacuacion_senapred", "puntos_encuentro_senapred"}
# Regiones de norte a sur, por su código INE.
ORDEN_REGIONES = ["15", "01", "02", "03", "04", "05", "13", "06", "07", "16", "08", "09", "14", "10", "11", "12"]
TODAS = "Todas"


def _ayuda(texto):
    etiqueta = QLabel(texto)
    etiqueta.setWordWrap(True)
    etiqueta.setStyleSheet("color:#5a6573")
    return etiqueta


def _normalizar(texto):
    """Texto sin tildes, en minúsculas y sin espacios de sobra, para comparar lo que se escribe con la lista."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return " ".join(sin_tildes.lower().split())


def creditos():
    etiqueta = QLabel("Atalaya {} · <a href='{}'>Dann LeBeau</a> by <a href='{}'>Geopolis</a>".format(
        version(), PERFIL_AUTOR, PERFIL_EMPRESA))
    etiqueta.setOpenExternalLinks(True)
    etiqueta.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    etiqueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
    etiqueta.setStyleSheet("color:#6b7280;font-size:10px")
    return etiqueta


def cita(cursiva=False):
    """Referencia del plugin en formato APA 7 (software), con el año de la versión actual."""
    titulo = "<i>Atalaya</i>" if cursiva else "Atalaya"
    return "LeBeau, D. ({}). {} (Versión {}) [Complemento de QGIS]. Geopolis. {}".format(
        ANIO_VERSION, titulo, version(), PERFIL_EMPRESA)


def como_citar():
    """La cita bajo el pie, con un enlace que la copia en texto plano."""
    etiqueta = QLabel("Cómo citar: {} · <a href='copiar'>Copiar</a>".format(cita(cursiva=True)))
    etiqueta.setWordWrap(True)
    etiqueta.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    etiqueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
    etiqueta.setStyleSheet("color:#6b7280;font-size:10px")
    etiqueta.setToolTip("Referencia en formato APA 7.")
    etiqueta.linkActivated.connect(lambda _enlace: QApplication.clipboard().setText(cita()))
    return etiqueta


class Arbol(QTreeWidget):
    """Árbol de amenazas: cada elemento se puede arrastrar al mapa o al panel de capas."""

    def mimeData(self, elementos):  # noqa: N802 (nombre de Qt)
        uris = []
        for elemento in elementos:
            objetivo = elemento.data(0, ROL)
            if not objetivo:
                continue
            uri = QgsMimeDataUtils.Uri()
            uri.layerType = "custom"
            uri.providerKey = PROVEEDOR
            uri.name = elemento.text(0)
            uri.uri = objetivo
            uris.append(uri)
        return QgsMimeDataUtils.encodeUriList(uris)


class ManejadorArrastre(QgsCustomDropHandler):
    """Recibe lo que se suelta en el mapa o en el panel de capas y se lo pasa al panel."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel

    def customUriProviderKey(self):  # noqa: N802 (nombre de QGIS)
        return PROVEEDOR

    def handleCustomUriDrop(self, uri):  # noqa: N802 (nombre de QGIS)
        self.panel.pedir(uri.uri)


class Panel(QDockWidget):
    def __init__(self, iface, padre=None):
        super().__init__("Atalaya", padre)
        self.setObjectName("atalaya_panel")
        self.iface = iface
        self.tarea = None
        self.clave_tarea = None
        self.pendientes = []
        self.claves_sub = {}  # en multiamenaza, la clave de cada amenaza al lanzar el cálculo
        self.resultados = {}  # clave (comuna, ajustes, carpeta) → resultado del proceso
        self.comunas = sorted(datos.comunas(), key=lambda c: (_normalizar(c["comuna"]), c["cut"]))

        cuerpo = QWidget()
        v = QVBoxLayout(cuerpo)
        v.addWidget(self._construir_comuna())
        v.addWidget(_ayuda("Doble clic o arrastra al mapa. Si el resultado no existe, se calcula primero."))
        v.addWidget(self._construir_arbol(), 1)
        v.addWidget(self._construir_ajustes())
        v.addWidget(self._construir_avance())
        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet("color:#b00020")
        v.addWidget(self.aviso)
        v.addWidget(creditos())
        v.addWidget(como_citar())
        self.setWidget(cuerpo)
        self._al_cambiar_comuna()

    # ---------------------------------------------------------------- construcción
    def _construir_comuna(self):
        """Región, provincia y comuna en cascada. La comuna también se puede escribir: región y provincia se
        completan solas."""
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self.region = QComboBox()
        self.region.addItem(TODAS, None)
        regiones = {c["cod_region"]: c["region"] for c in self.comunas}
        for cod in sorted(regiones, key=lambda r: (ORDEN_REGIONES.index(r) if r in ORDEN_REGIONES else 99, r)):
            self.region.addItem(nombre_propio(regiones[cod]), cod)
        self.provincia = QComboBox()
        self.comuna = QComboBox()
        self.comuna.setEditable(True)
        self.comuna.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completar = QCompleter(self.comuna.model(), self.comuna)
        completar.setFilterMode(Qt.MatchFlag.MatchContains)
        completar.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.comuna.setCompleter(completar)
        self.comuna.lineEdit().setPlaceholderText("Escribe o elige la comuna")
        self._llenar_provincias()
        self._llenar_comunas()
        ultima = QgsSettings().value(CLAVE + "cut", "")
        if ultima and any(c["cut"] == ultima for c in self.comunas):
            self.seleccionar(ultima)
        self.region.currentIndexChanged.connect(self._al_cambiar_region)
        self.provincia.currentIndexChanged.connect(self._al_cambiar_provincia)
        self.comuna.currentTextChanged.connect(self._al_cambiar_comuna)
        self.info_comuna = _ayuda("")
        f.addRow("Región", self.region)
        f.addRow("Provincia", self.provincia)
        f.addRow("Comuna", self.comuna)
        f.addRow(self.info_comuna)
        return w

    def _filtradas(self):
        region, provincia = self.region.currentData(), self.provincia.currentData()
        return [c for c in self.comunas if (region is None or c["cod_region"] == region)
                and (provincia is None or c["provincia"] == provincia)]

    def _llenar_provincias(self, provincia=None):
        region = self.region.currentData()
        nombres = sorted({c["provincia"] for c in self.comunas if region is None or c["cod_region"] == region},
                         key=_normalizar)
        self.provincia.blockSignals(True)
        self.provincia.clear()
        self.provincia.addItem(TODAS, None)
        for nombre in nombres:
            self.provincia.addItem(nombre_propio(nombre), nombre)
        self.provincia.setCurrentIndex(max(self.provincia.findData(provincia), 0) if provincia else 0)
        self.provincia.blockSignals(False)

    def _llenar_comunas(self, cut=None):
        self.comuna.blockSignals(True)
        self.comuna.clear()
        for c in self._filtradas():
            self.comuna.addItem(nombre_propio(c["comuna"]), c["cut"])
        self.comuna.setCurrentIndex(self.comuna.findData(cut) if cut else -1)
        if self.comuna.currentIndex() < 0:
            self.comuna.setEditText("")
        self.comuna.blockSignals(False)

    def seleccionar(self, cut):
        """Deja elegidas la región, la provincia y la comuna de `cut`."""
        c = datos.comuna(cut)
        self.region.blockSignals(True)
        self.region.setCurrentIndex(self.region.findData(c["cod_region"]))
        self.region.blockSignals(False)
        self._llenar_provincias(c["provincia"])
        self._llenar_comunas(cut)
        if hasattr(self, "info_comuna"):
            self._al_cambiar_comuna()

    def _al_cambiar_region(self, *_):
        self._llenar_provincias()
        self._llenar_comunas()
        self._al_cambiar_comuna()

    def _al_cambiar_provincia(self, *_):
        provincia = self.provincia.currentData()
        if provincia is not None and self.region.currentData() is None:
            # elegida la provincia con "Todas" las regiones: se completa la región
            cod = next(c["cod_region"] for c in self.comunas if c["provincia"] == provincia)
            self.region.blockSignals(True)
            self.region.setCurrentIndex(self.region.findData(cod))
            self.region.blockSignals(False)
            self._llenar_provincias(provincia)
        self._llenar_comunas()
        self._al_cambiar_comuna()

    def _sincronizar_region(self, cut):
        """Si la comuna se escribió, muestra su región y su provincia sin rehacer la lista de comunas."""
        c = datos.comuna(cut)
        if self.region.currentData() == c["cod_region"] and self.provincia.currentData() == c["provincia"]:
            return
        self.region.blockSignals(True)
        self.region.setCurrentIndex(self.region.findData(c["cod_region"]))
        self.region.blockSignals(False)
        self._llenar_provincias(c["provincia"])

    def _construir_arbol(self):
        self.arbol = Arbol()
        self.arbol.setHeaderHidden(True)
        self.arbol.setColumnCount(2)
        self.arbol.setDragEnabled(True)
        self.arbol.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.arbol.itemDoubleClicked.connect(lambda elemento, _col: self.pedir(elemento.data(0, ROL)))
        self.ramas = {}
        self.elementos_de = {}
        for amenaza, (texto_rama, lista, _titulo) in AMENAZAS.items():
            rama = QTreeWidgetItem(self.arbol, [texto_rama])
            rama.setData(0, ROL, amenaza)
            rama.setToolTip(0, "Todas las capas de {} de la comuna.".format(texto_rama.lower()))
            elementos = {}
            for objetivo, texto, ayuda in lista:
                elemento = QTreeWidgetItem(rama, [texto])
                elemento.setData(0, ROL, amenaza + ":" + objetivo)
                elemento.setToolTip(0, ayuda)
                elementos[objetivo] = elemento
            self.ramas[amenaza] = rama
            self.elementos_de[amenaza] = elementos
            rama.setExpanded(True)
        self.tsunami = self.ramas["tsunami"]
        self.elementos = self.elementos_de["tsunami"]
        for texto in PROXIMAMENTE:
            elemento = QTreeWidgetItem(self.arbol, [texto, "próximamente"])
            elemento.setFlags(Qt.ItemFlag.NoItemFlags)
        self.arbol.resizeColumnToContents(0)
        return self.arbol

    def _construir_ajustes(self):
        caja = QgsCollapsibleGroupBox("Ajustes")
        f = QFormLayout(caja)
        s = QgsSettings()
        self.cota = QDoubleSpinBox()
        self.cota.setRange(1, 100)
        self.cota.setDecimals(0)
        self.cota.setSuffix(" m")
        self.cota.setValue(float(s.value(CLAVE + "cota", 30)))
        self.cota.setToolTip("Terreno a esta altura o menos y conectado con el mar. 30 m es el criterio general de "
                             "SENAPRED. Solo manda donde SENAPRED no publica área de evacuación.")
        self.tope = QSpinBox()
        self.tope.setRange(0, 50000)
        self.tope.setSingleStep(500)
        self.tope.setSuffix(" m")
        self.tope.setSpecialValueText("sin tope")
        self.tope.setValue(int(s.value(CLAVE + "tope", 0)))
        self.v_normal = QDoubleSpinBox()
        self.v_normal.setRange(0.3, 3.0)
        self.v_normal.setSingleStep(0.1)
        self.v_normal.setSuffix(" m/s")
        self.v_normal.setValue(float(s.value(CLAVE + "v_normal", 1.0)))
        self.v_reducida = QDoubleSpinBox()
        self.v_reducida.setRange(0.2, 3.0)
        self.v_reducida.setSingleStep(0.1)
        self.v_reducida.setSuffix(" m/s")
        self.v_reducida.setValue(float(s.value(CLAVE + "v_reducida", 0.7)))
        self.minutos = QSpinBox()
        self.minutos.setRange(0, 240)
        self.minutos.setSuffix(" min")
        self.minutos.setSpecialValueText("no indicar")
        self.minutos.setValue(int(s.value(CLAVE + "minutos", 0)))
        self.minutos.setToolTip("Si lo indicas, la ficha dice cuántas personas viven donde salir caminando toma más "
                                "que eso.")
        self.carpeta = QLineEdit(s.value(CLAVE + "carpeta", os.path.join(os.path.expanduser("~"), "Documents",
                                                                          "Atalaya")))
        elegir = QPushButton("…")
        elegir.setToolTip("Elegir la carpeta de resultados")
        elegir.clicked.connect(self._elegir_carpeta)
        fila = QHBoxLayout()
        fila.addWidget(self.carpeta, 1)
        fila.addWidget(elegir)
        self.hand = QDoubleSpinBox()
        self.hand.setRange(1, 30)
        self.hand.setDecimals(0)
        self.hand.setSuffix(" m")
        self.hand.setValue(float(s.value(CLAVE + "hand", 5)))
        self.hand.setToolTip("Terreno a esta altura o menos sobre la quebrada más cercana (y no más bajo que eso).")
        self.cuenca = QDoubleSpinBox()
        self.cuenca.setRange(0.01, 10)
        self.cuenca.setDecimals(2)
        self.cuenca.setSingleStep(0.05)
        self.cuenca.setSuffix(" km²")
        self.cuenca.setValue(float(s.value(CLAVE + "cuenca", 0.1)))
        self.cuenca.setToolTip("Un cauce cuenta como quebrada desde que su cuenca tiene esta superficie.")
        self.melton = QDoubleSpinBox()
        self.melton.setRange(0.05, 2)
        self.melton.setDecimals(2)
        self.melton.setSingleStep(0.05)
        self.melton.setValue(float(s.value(CLAVE + "melton", 0.3)))
        self.melton.setToolTip("Índice de Melton: desnivel de la cuenca dividido por la raíz de su área. Desde 0,3 "
                               "la cuenca puede generar flujos de detritos (Wilford et al. 2004).")
        self.ancho = QSpinBox()
        self.ancho.setRange(30, 2000)
        self.ancho.setSingleStep(50)
        self.ancho.setSuffix(" m")
        self.ancho.setValue(int(s.value(CLAVE + "ancho", 400)))
        self.ancho.setToolTip("La franja llega hasta esta distancia en línea recta de la vegetación combustible.")
        self.parche = QSpinBox()
        self.parche.setRange(1, 5000)
        self.parche.setSingleStep(10)
        self.parche.setSuffix(" ha")
        self.parche.setValue(int(s.value(CLAVE + "parche", 50)))
        self.parche.setToolTip("Las manchas de vegetación más chicas (plazas, parques urbanos) no cuentan.")
        f.addRow(_ayuda("Los valores por defecto sirven para la mayoría de los casos."))
        f.addRow(_ayuda("Tsunami"))
        f.addRow("Cota", self.cota)
        f.addRow("Distancia a la costa", self.tope)
        f.addRow(_ayuda("Aluvión"))
        f.addRow("Altura sobre la quebrada", self.hand)
        f.addRow("Cuenca mínima", self.cuenca)
        f.addRow("Índice de Melton", self.melton)
        f.addRow(_ayuda("Incendio forestal"))
        f.addRow("Ancho de la franja", self.ancho)
        f.addRow("Mancha mínima", self.parche)
        f.addRow(_ayuda("Tiempo para salir"))
        f.addRow("Marcha", self.v_normal)
        f.addRow("Movilidad reducida", self.v_reducida)
        f.addRow("Minutos disponibles", self.minutos)
        f.addRow("Carpeta", fila)
        for campo in (self.cota, self.tope, self.hand, self.cuenca, self.melton, self.ancho, self.parche,
                      self.v_normal, self.v_reducida, self.minutos):
            campo.valueChanged.connect(self._marcar_estado)
        self.carpeta.textChanged.connect(self._marcar_estado)
        caja.setCollapsed(True)
        return caja

    def _construir_avance(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        self.barra = QProgressBar()
        self.barra.setRange(0, 100)
        self.cancelar = QPushButton("Cancelar")
        self.cancelar.clicked.connect(self._cancelar)
        fila = QHBoxLayout()
        fila.addWidget(self.barra, 1)
        fila.addWidget(self.cancelar)
        v.addWidget(self.estado)
        v.addLayout(fila)
        self._mostrar_avance(False)
        return w

    # ---------------------------------------------------------------- estado
    def cut_actual(self):
        """CUT de la comuna escrita, o None si no corresponde a una sola comuna de la lista.

        Vale el nombre de la lista o escrito a mano ("arica", "Valparaiso"), sin importar mayúsculas ni tildes,
        aunque la comuna no esté en la región o provincia elegidas. Un nombre a medias no vale.
        """
        texto = _normalizar(self.comuna.currentText())
        if not texto:
            return None
        nombre = [c["cut"] for c in self.comunas if _normalizar(nombre_propio(c["comuna"])) == texto]
        for i in range(self.comuna.count()):
            if _normalizar(self.comuna.itemText(i)) == texto:
                return self.comuna.itemData(i)
        return nombre[0] if len(nombre) == 1 else None

    def parametros(self, amenaza="tsunami"):
        comunes = {
            "velocidades": [round(self.v_normal.value(), 2), round(self.v_reducida.value(), 2)],
            "minutos_disponibles": int(self.minutos.value()) or None,
        }
        if amenaza == "aluvion":
            return dict(comunes, hand_m=float(self.hand.value()), cuenca_km2=round(self.cuenca.value(), 2),
                        melton=round(self.melton.value(), 2))
        if amenaza == "incendio":
            return dict(comunes, ancho_m=float(self.ancho.value()), parche_ha=float(self.parche.value()))
        if amenaza == "multiamenaza":
            todos = {}
            for a in SIMPLES:
                todos.update(self.parametros(a))
            return todos
        return dict(comunes, cota_m=float(self.cota.value()), tope_m=float(self.tope.value()) or None)

    def _clave(self, cut, amenaza="tsunami"):
        """(comuna, amenaza y ajustes, carpeta): un resultado sirve mientras no cambie ninguno de los tres."""
        ajustes = dict(self.parametros(amenaza), amenaza=amenaza)
        return cut, json.dumps(ajustes, sort_keys=True), self.carpeta.text().strip()

    def _al_cambiar_comuna(self, *_):
        cut = self.cut_actual()
        if cut:
            self._sincronizar_region(cut)
        con_senapred = bool(cut and datos.comuna(cut)["senapred_tsunami"])
        for objetivo in SOLO_SENAPRED:
            elemento = self.elementos[objetivo]
            elemento.setDisabled(bool(cut) and not con_senapred)
        if not cut:
            self.info_comuna.setText("")
        elif con_senapred:
            self.info_comuna.setText("SENAPRED publica área de evacuación por tsunami para esta comuna.")
        else:
            self.info_comuna.setText("SENAPRED no publica área de evacuación por tsunami para esta comuna: se usa la "
                                     "zona modelada por cota, si la comuna toca el mar.")
        self._marcar_estado()

    def _marcar_estado(self, *_):
        cut = self.cut_actual()
        for amenaza, rama in self.ramas.items():
            listo = bool(cut) and self._clave(cut, amenaza) in self.resultados
            rama.setText(1, "calculado" if listo else "")
        self.arbol.resizeColumnToContents(0)

    def _mostrar_avance(self, visible):
        for w in (self.estado, self.barra, self.cancelar):
            w.setVisible(visible)

    # ---------------------------------------------------------------- pedidos
    def _validar(self):
        if not self.carpeta.text().strip():
            return "Indica en Ajustes una carpeta para guardar los resultados."
        if self.v_reducida.value() > self.v_normal.value():
            return "En Ajustes, la velocidad con movilidad reducida no puede ser mayor que la de marcha."
        return None

    def pedir(self, objetivo):
        """Entrega `objetivo` ("<amenaza>" o "<amenaza>:<capa o mapa>"), calculando antes si hace falta.

        Devuelve True si quedó entregado o en espera del cálculo.
        """
        self.aviso.setText("")
        amenaza = (objetivo or "").partition(":")[0]
        if amenaza not in AMENAZAS:
            return False
        cut = self.cut_actual()
        if not cut:
            self.aviso.setText("Elige una comuna para empezar: arriba, en Región, Provincia y Comuna.")
            self.comuna.setFocus()
            return False
        error = self._validar()
        if error:
            self.aviso.setText(error)
            return False
        clave = self._clave(cut, amenaza)
        if clave in self.resultados:
            self._entregar(self.resultados[clave], objetivo)
            return True
        if self.tarea is not None:
            if clave == self.clave_tarea:
                if objetivo not in self.pendientes:
                    self.pendientes.append(objetivo)
                return True  # el doble clic no lanza un segundo cálculo
            self.aviso.setText("Hay un cálculo en curso para otra comuna, otra amenaza o con otros ajustes: espera a "
                               "que termine o cancélalo.")
            return False
        self.pendientes = [objetivo]
        self._lanzar(cut, clave)
        return True

    def _lanzar(self, cut, clave):
        s = QgsSettings()
        for nombre, valor in (("cut", cut), ("cota", self.cota.value()), ("tope", self.tope.value()),
                              ("hand", self.hand.value()), ("cuenca", self.cuenca.value()),
                              ("melton", self.melton.value()), ("ancho", self.ancho.value()),
                              ("parche", self.parche.value()),
                              ("v_normal", self.v_normal.value()), ("v_reducida", self.v_reducida.value()),
                              ("minutos", self.minutos.value()), ("carpeta", clave[2])):
            s.setValue(CLAVE + nombre, valor)
        from .tarea import Tarea
        amenaza = json.loads(clave[1])["amenaza"]
        nombre = re.sub(r"[^A-Za-z0-9_-]+", "_", nombre_propio(datos.comuna(cut)["comuna"]))
        carpeta = os.path.join(clave[2], "{}_{}_{}".format(amenaza, nombre, datetime.datetime.now().strftime(
            "%Y%m%d_%H%M%S")))
        self.clave_tarea = clave
        previos = None
        if amenaza == "multiamenaza":
            # las amenazas ya calculadas con los mismos ajustes no se repiten; las nuevas quedan en su rama
            self.claves_sub = {a: self._clave(cut, a) for a in SIMPLES}
            previos = {a: self.resultados[k] for a, k in self.claves_sub.items() if k in self.resultados}
        self.barra.setValue(0)
        self.estado.setText("Empezando… La primera vez en una región se descarga la cartografía del Censo 2024 "
                            "(de 5 a 250 MB). Puedes seguir usando QGIS.")
        self.cancelar.setEnabled(True)
        self._mostrar_avance(True)
        self.tarea = Tarea(amenaza, cut, carpeta, self.parametros(amenaza), self._avance, self._fin, previos)
        QgsApplication.taskManager().addTask(self.tarea)

    def _avance(self, pct, texto):
        self.barra.setValue(pct)
        if texto:
            self.estado.setText(texto)

    def _cancelar(self):
        if self.tarea is not None:
            self.cancelar.setEnabled(False)
            self.estado.setText("Cancelando…")
            self.tarea.cancel()

    def _fin(self, ok, resultado, error):
        clave, pendientes = self.clave_tarea, self.pendientes
        self.tarea, self.clave_tarea, self.pendientes = None, None, []
        self.cancelar.setEnabled(False)
        if not ok:
            self.estado.setText(error or "No se pudo terminar el análisis.")
            self.barra.setVisible(False)
            self.cancelar.setVisible(False)
            return
        self._mostrar_avance(False)
        self.resultados[clave] = resultado
        self._exportar_mapa(resultado)
        for a, r in (resultado.get("subresultados") or {}).items():
            if r is not None and self.claves_sub[a] not in self.resultados:
                self.resultados[self.claves_sub[a]] = r
                self._exportar_mapa(r)
        self._marcar_estado()
        for objetivo in pendientes:
            self._entregar(resultado, objetivo)

    def _exportar_mapa(self, r):
        """Deja mapa.pdf en la carpeta del resultado, con capas temporales que no se agregan al panel de capas."""
        from . import mapa
        proyecto = QgsProject.instance()
        velocidad = r["parametros"]["velocidades"][0]
        temporales = [c for c in (capas.crear(r["gpkg"], n, velocidad) for n in capas.NOMBRES) if c is not None]
        for capa in temporales:
            proyecto.addMapLayer(capa, False)
        fuentes = sorted({f["fuente"].split(",")[0].split(" (")[0] for f in r["fuentes"]})
        try:
            mapa.exportar(temporales, "{}: {}".format(AMENAZAS[r.get("amenaza", "tsunami")][2], r["comuna"]),
                          "Región {} · {} · Atalaya {}".format(r["region"], r["fecha"], r["version"]),
                          fuentes, os.path.join(r["carpeta"], "mapa.pdf"))
        except Exception as err:  # el mapa es un extra: si falla, la ficha y las capas siguen disponibles
            self.aviso.setText("No se pudo exportar el mapa en PDF: {}".format(err))
        finally:
            for capa in temporales:
                proyecto.removeMapLayer(capa.id())

    def _entregar(self, r, objetivo):
        amenaza, _sep, parte = objetivo.partition(":")
        titulo = "{} · {}".format(AMENAZAS[amenaza][0], r["comuna"])
        velocidad = r["parametros"]["velocidades"][0]
        if not parte:
            cargadas = capas.cargar(r["gpkg"], titulo, velocidad)
            claves = ("evacuación", "modelada", "aluvión", "interfaz", "juntan")
            principal = [c for c in cargadas if any(t in c.name() for t in claves)]
            self._encuadrar((principal or cargadas or [None])[0])
            return
        if parte == "mapa":
            ruta = os.path.join(r["carpeta"], "mapa.pdf")
            if os.path.exists(ruta):
                QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))
            else:
                self.aviso.setText("No se encontró {}.".format(ruta))
            return
        capa = capas.cargar_capa(r["gpkg"], parte, titulo, velocidad)
        if capa is None:
            self.aviso.setText("Esta comuna no tiene datos de \"{}\".".format(
                self.elementos_de[amenaza][parte].text(0)))
            return
        self._encuadrar(capa)

    def _encuadrar(self, capa):
        canvas = self.iface.mapCanvas() if self.iface is not None else None
        if capa is None or canvas is None:
            return
        canvas.setExtent(canvas.mapSettings().layerExtentToOutputExtent(capa, capa.extent()))
        canvas.refresh()

    def _elegir_carpeta(self):
        ruta = QFileDialog.getExistingDirectory(self, "Carpeta de resultados", self.carpeta.text())
        if ruta:
            self.carpeta.setText(ruta)

    def detener(self):
        """Cancela el cálculo en curso (al descargar el plugin)."""
        if self.tarea is not None:
            self.tarea.cancel()
            self.tarea = None
