"""Censo de Población y Vivienda 2024 (INE): límite comunal y manzanas/entidades con sus variables.

La cartografía censal del INE viene en un GeoPackage por región. Se usan dos capas que juntas suman la población
de la comuna: Manzanas_CPV24 (manzanas urbanas y de aldeas) y Entidades_CPV24 (entidades rurales). La capa
Aldeas_CPV24 no se usa porque repite lo que ya está en las manzanas de aldea.
"""

import os
import zipfile

from osgeo import ogr

from . import descarga
from ..nucleo import geo
from ..nucleo.poblacion import VARIABLES

BUCKET = "https://storage.googleapis.com/bktdescargascenso2024/Cartografia/GPKG"
FUENTE = "INE, Censo de Población y Vivienda 2024 (cartografía censal)"
LICENCIA = "CC BY-SA 4.0 (INE): citar \"Fuente: INE, Censo de Población y Vivienda 2024\""
CAPAS = ("Manzanas_CPV24", "Entidades_CPV24")


def gpkg_region(cod_region, cache=None):
    cache = cache or descarga.carpeta_cache()
    nombre = "Cartografia_censo2024_R{}".format(cod_region)
    carpeta = os.path.join(cache, "censo2024")
    gpkg = os.path.join(carpeta, nombre + ".gpkg")
    if os.path.exists(gpkg):
        return gpkg
    zip_ = descarga.en_cache("{}/{}.zip".format(BUCKET, nombre), os.path.join(carpeta, nombre + ".zip"),
                             dias=3650, timeout=1800)
    with zipfile.ZipFile(zip_) as z:
        miembro = [n for n in z.namelist() if n.lower().endswith(".gpkg")]
        if not miembro:
            raise descarga.ErrorDescarga("El zip del INE no trae un GeoPackage: " + zip_)
        with z.open(miembro[0]) as origen, open(gpkg + ".parcial", "wb") as destino:
            while True:
                bloque = origen.read(1 << 20)
                if not bloque:
                    break
                destino.write(bloque)
    os.replace(gpkg + ".parcial", gpkg)
    return gpkg


def url_region(cod_region):
    return "{}/Cartografia_censo2024_R{}.zip".format(BUCKET, cod_region)


def _filtro(cut):
    return "CAST(CUT AS INTEGER) = {}".format(int(cut))


def limite_comuna(gpkg, cut, srs_destino):
    ds = ogr.Open(gpkg)
    capa = ds.GetLayerByName("Comunal_CPV24")
    capa.SetAttributeFilter(_filtro(cut))
    a_destino = geo.transformador(capa.GetSpatialRef().Clone(), srs_destino)
    geoms = [geo.reproyectar(f.GetGeometryRef(), a_destino) for f in capa if f.GetGeometryRef() is not None]
    if not geoms:
        raise KeyError("La cartografía del INE no trae la comuna {}".format(cut))
    return geo.multipoligono(geoms)


def _valor(f, campo):
    if f.GetFieldIndex(campo) < 0 or not f.IsFieldSetAndNotNull(campo):
        return None
    return f.GetFieldAsDouble(campo)


def manzanas(gpkg, cut, srs_destino):
    """Manzanas y entidades rurales de la comuna, reproyectadas, con las variables de la ficha."""
    ds = ogr.Open(gpkg)
    resultado = []
    for nombre in CAPAS:
        capa = ds.GetLayerByName(nombre)
        capa.SetAttributeFilter(_filtro(cut))
        a_destino = geo.transformador(capa.GetSpatialRef().Clone(), srs_destino)
        for f in capa:
            g = f.GetGeometryRef()
            if g is None or g.IsEmpty():
                continue
            g = geo.valida(geo.reproyectar(g, a_destino))
            if g is None or g.IsEmpty():
                continue
            fila = {
                "geom": g,
                "manzent": f.GetFieldAsString("MANZENT") if f.GetFieldIndex("MANZENT") >= 0 else "",
                "tipo": ("entidad rural" if nombre == "Entidades_CPV24"
                         else "manzana de aldea" if f.GetFieldAsString("TIPO_MZ") == "ALDEA" else "manzana urbana"),
                "localidad": f.GetFieldAsString("LOCALIDAD") if f.GetFieldIndex("LOCALIDAD") >= 0 else "",
                "entidad": f.GetFieldAsString("ENTIDAD") if f.GetFieldIndex("ENTIDAD") >= 0 else "",
            }
            for v in VARIABLES:
                fila[v] = _valor(f, v)
            resultado.append(fila)
    return resultado
