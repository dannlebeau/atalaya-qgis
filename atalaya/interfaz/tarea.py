"""Tarea en segundo plano: el análisis no congela QGIS y se puede cancelar."""

import traceback

from qgis.core import QgsTask

from ..proceso import aluvion, incendio, multiamenaza, tsunami

PROCESOS = {"tsunami": tsunami, "aluvion": aluvion, "incendio": incendio, "multiamenaza": multiamenaza}

# QGIS 3 expone QgsTask.CanCancel; QGIS 4 solo la forma con alcance.
PUEDE_CANCELAR = getattr(QgsTask, "CanCancel", None) or QgsTask.Flag.CanCancel


class Tarea(QgsTask):
    """Corre el proceso de una amenaza ("tsunami", "aluvion", "incendio" o "multiamenaza") para una comuna.

    `previos`: solo multiamenaza, los resultados de cada amenaza ya calculados con los mismos ajustes.
    """

    def __init__(self, amenaza, cut, carpeta, parametros, al_avanzar, al_terminar, previos=None):
        super().__init__("Atalaya: {}".format(amenaza), PUEDE_CANCELAR)
        self.proceso = PROCESOS[amenaza]
        self.cut = cut
        self.carpeta = carpeta
        self.parametros = parametros
        self.al_avanzar = al_avanzar
        self.al_terminar = al_terminar
        self.previos = previos
        self.resultado = None
        self.error = None
        self.texto = ""
        self.progressChanged.connect(lambda _p: self.al_avanzar(int(self.progress()), self.texto))

    def run(self):
        def avance(pct, texto):
            self.texto = texto
            self.setProgress(pct)

        try:
            extra = {"previos": self.previos} if self.previos else {}
            self.resultado = self.proceso.ejecutar(self.cut, self.carpeta, self.parametros, avance=avance,
                                                   cancelado=self.isCanceled, **extra)
            return True
        except tsunami.Cancelado:
            self.error = "Se canceló el análisis."
        except (tsunami.SinCosta, aluvion.SinQuebradas, incendio.SinVegetacion, multiamenaza.SinAmenazas) as err:
            self.error = str(err)
        except Exception as err:  # el error se muestra al usuario, con el detalle para reportarlo
            self.error = "No se pudo terminar el análisis: {}\n\n{}".format(err, traceback.format_exc())
        return False

    def finished(self, ok):
        self.al_terminar(ok, self.resultado, self.error)
