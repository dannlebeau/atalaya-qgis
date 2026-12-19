"""Mapa listo para imprimir (PDF A4 horizontal): zona, minutos por manzana, leyenda, escala y fuentes."""

from qgis.core import (
    QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemScaleBar,
    QgsLayoutPoint, QgsLayoutSize, QgsPrintLayout, QgsProject, QgsRasterLayer, QgsRectangle, QgsTextFormat,
    QgsUnitTypes,
)
from qgis.PyQt.QtGui import QFont

OSM = "type=xyz&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png&zmax=19&zmin=0"
MM = QgsUnitTypes.LayoutMillimeters if hasattr(QgsUnitTypes, "LayoutMillimeters") else \
    QgsUnitTypes.LayoutUnit.LayoutMillimeters


def _etiqueta(layout, texto, x, y, ancho, alto, tamano, negrita=False):
    item = QgsLayoutItemLabel(layout)
    item.setText(texto)
    fuente = QFont("Arial")
    fuente.setBold(negrita)
    formato = QgsTextFormat()
    formato.setFont(fuente)
    formato.setSize(tamano)
    item.setTextFormat(formato)
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    item.attemptResize(QgsLayoutSize(ancho, alto, MM))
    layout.addLayoutItem(item)
    return item


def exportar(capas, titulo, subtitulo, fuentes, ruta_pdf, mapa_base=True):
    """Arma la lámina con `capas` (la primera queda arriba) y la exporta. Devuelve True si se pudo."""
    proyecto = QgsProject.instance()
    layout = QgsPrintLayout(proyecto)
    layout.initializeDefaults()
    pagina = layout.pageCollection().page(0)
    pagina.setPageSize("A4", pagina.Orientation.Landscape if hasattr(pagina, "Orientation") else pagina.Landscape)

    capas_mapa = list(capas)
    base = None
    if mapa_base:
        base = QgsRasterLayer(OSM, "OpenStreetMap", "wms")
        if base.isValid():
            proyecto.addMapLayer(base, False)
            capas_mapa.append(base)
        else:
            base = None

    mapa = QgsLayoutItemMap(layout)
    mapa.attemptMove(QgsLayoutPoint(8, 24, MM))
    mapa.attemptResize(QgsLayoutSize(198, 176, MM))
    mapa.setLayers(capas_mapa)
    # encuadre en la zona principal (la de evacuación, la modelada, la franja de interfaz o la de multiamenaza)
    zona = [c for c in capas if any(t in c.name() for t in ("evacuación", "modelada", "interfaz", "juntan"))]
    extension = QgsRectangle((zona or capas)[0].extent())
    extension.scale(1.15)
    mapa.setCrs(capas[0].crs())
    mapa.zoomToExtent(extension)
    mapa.setFrameEnabled(True)
    layout.addLayoutItem(mapa)

    _etiqueta(layout, titulo, 8, 6, 280, 10, 18, True)
    _etiqueta(layout, subtitulo, 8, 15, 280, 7, 10)

    leyenda = QgsLayoutItemLegend(layout)
    leyenda.setLinkedMap(mapa)
    leyenda.setTitle("Leyenda")
    leyenda.setAutoUpdateModel(False)
    modelo = leyenda.model().rootGroup()
    modelo.clear()
    for capa in capas:
        modelo.addLayer(capa)
    leyenda.attemptMove(QgsLayoutPoint(211, 24, MM))
    leyenda.attemptResize(QgsLayoutSize(80, 110, MM))
    layout.addLayoutItem(leyenda)

    escala = QgsLayoutItemScaleBar(layout)
    escala.setStyle("Single Box")
    escala.setLinkedMap(mapa)
    escala.applyDefaultSize()
    escala.attemptMove(QgsLayoutPoint(10, 186, MM))
    layout.addLayoutItem(escala)

    texto_fuentes = "Fuentes: " + "; ".join(fuentes) + ("; mapa base © OpenStreetMap contributors" if base else "")
    _etiqueta(layout, texto_fuentes, 211, 140, 80, 60, 6)
    _etiqueta(layout, "Análisis preliminar: no reemplaza los estudios oficiales de cada amenaza ni las "
                      "instrucciones de la autoridad. Atalaya.", 8, 201, 198, 6, 6)

    resultado = QgsLayoutExporter(layout).exportToPdf(ruta_pdf, QgsLayoutExporter.PdfExportSettings())
    if base is not None:
        proyecto.removeMapLayer(base.id())
    exito = getattr(QgsLayoutExporter, "Success", None)
    if exito is None:
        exito = QgsLayoutExporter.ExportResult.Success
    return resultado == exito
