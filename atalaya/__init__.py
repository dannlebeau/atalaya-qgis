"""Atalaya: amenazas naturales y población expuesta en Chile, explicado en simple."""

import configparser
import os


def version():
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(os.path.join(os.path.dirname(os.path.abspath(__file__)), "metadata.txt"), encoding="utf-8")
    return cp.get("general", "version")


def classFactory(iface):  # noqa: N802 (nombre que exige QGIS)
    from .plugin import Atalaya
    return Atalaya(iface)
