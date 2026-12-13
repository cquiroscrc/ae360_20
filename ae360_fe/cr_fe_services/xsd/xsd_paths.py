# -*- coding: utf-8 -*-
"""Rutas de esquemas XSD: caché bajo data_dir (escribible por Odoo) o copia en el addon."""

from __future__ import annotations

import os


def directorio_paquete_cr_fe() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def directorio_cache_xsd_v44() -> str | None:
    """Ruta de caché si Odoo está cargado y hay data_dir; si no, None."""
    try:
        from odoo.tools import config

        data_dir = (config.get("data_dir") or "").strip()
        if not data_dir:
            return None
        return os.path.join(data_dir, "ae360_fe", "xsd_v44_cache")
    except Exception:  # noqa: BLE001
        return None


def directorio_escritura_sincronizacion_xsd() -> str:
    """Donde guardar XSD descargados: caché bajo data_dir, o el addon si no hay data_dir."""
    cache = directorio_cache_xsd_v44()
    if cache:
        return cache
    return directorio_paquete_cr_fe()


def bases_busqueda_xsd_en_orden() -> list[str]:
    """Orden: caché primero (sincronización reciente), luego archivos versionados en el addon."""
    orden: list[str] = []
    cache = directorio_cache_xsd_v44()
    if cache:
        orden.append(cache)
    paquete = directorio_paquete_cr_fe()
    if paquete not in orden:
        orden.append(paquete)
    return orden


def directorio_tiene_xsd_v44(ruta_directorio_v44: str) -> bool:
    if not os.path.isdir(ruta_directorio_v44):
        return False
    try:
        return any(n.endswith(".xsd") for n in os.listdir(ruta_directorio_v44))
    except OSError:
        return False


def directorio_xsd_v44_resuelto() -> str:
    """Carpeta xsd/v4.4 con contenido usable; por defecto la del addon."""
    for base in bases_busqueda_xsd_en_orden():
        d = os.path.join(base, "xsd", "v4.4")
        if directorio_tiene_xsd_v44(d):
            return d
    return os.path.join(directorio_paquete_cr_fe(), "xsd", "v4.4")


def ruta_esquema_v44_resuelta(nombre_archivo: str) -> str:
    """Primera ruta existente al XSD pedido (caché luego addon)."""
    for base in bases_busqueda_xsd_en_orden():
        ruta = os.path.join(base, "xsd", "v4.4", nombre_archivo)
        if os.path.isfile(ruta):
            return ruta
    return os.path.join(directorio_paquete_cr_fe(), "xsd", "v4.4", nombre_archivo)
