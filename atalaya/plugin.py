"""Entrada del plugin en QGIS: menú, botón en la barra y panel lateral."""

import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon

try:  # Qt6 (QGIS 4)
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5 (QGIS 3)
    from qgis.PyQt.QtWidgets import QAction

MENU = "&Atalaya"


class Atalaya:
    def __init__(self, iface):
        self.iface = iface
        self.accion = None
        self.panel = None
        self.manejador = None

    def initGui(self):  # noqa: N802 (nombre que exige QGIS)
        icono = QIcon(os.path.join(os.path.dirname(__file__), "icono.svg"))
        self.accion = QAction(icono, "Atalaya: amenazas y población expuesta", self.iface.mainWindow())
        self.accion.setObjectName("atalaya_panel")
        self.accion.setCheckable(True)
        self.accion.toggled.connect(self.mostrar)
        self.iface.addPluginToMenu(MENU, self.accion)
        self.iface.addToolBarIcon(self.accion)

    def unload(self):
        if self.panel is not None:
            self.panel.detener()
            if self.manejador is not None:
                self.iface.unregisterCustomDropHandler(self.manejador)
                self.manejador = None
            self.iface.removeDockWidget(self.panel)
            self.panel.deleteLater()
            self.panel = None
        if self.accion is not None:
            self.iface.removePluginMenu(MENU, self.accion)
            self.iface.removeToolBarIcon(self.accion)
            self.accion.deleteLater()
            self.accion = None

    def mostrar(self, visible=True):
        """Abre o cierra el panel. Se crea la primera vez que se abre."""
        if self.panel is None:
            if not visible:
                return
            from .interfaz.panel import ManejadorArrastre, Panel
            self.panel = Panel(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel)
            self.manejador = ManejadorArrastre(self.panel)
            self.iface.registerCustomDropHandler(self.manejador)
            self.panel.visibilityChanged.connect(self._sincronizar)
        self.panel.setVisible(visible)
        if visible:
            self.panel.raise_()

    def _sincronizar(self, visible):
        # cerrar el panel con su X desmarca el botón
        if self.accion is not None and self.accion.isChecked() != visible:
            self.accion.blockSignals(True)
            self.accion.setChecked(visible)
            self.accion.blockSignals(False)
