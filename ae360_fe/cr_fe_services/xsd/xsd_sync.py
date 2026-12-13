# -*- coding: utf-8 -*-
"""Descarga de esquemas XSD v4.4 y xmldsig (dependencia relativa de los XSD)."""

from __future__ import annotations

import logging
import os
import urllib.error
import urllib.request

from . import xsd_paths

_log = logging.getLogger(__name__)

URL_XMLDSIG_W3C = "https://www.w3.org/TR/xmldsig-core/xmldsig-core-schema.xsd"

# Ruta relativa en XSD: ../../xmldsig-core-schema.xsd desde xsd/v4.4/
NOMBRE_ARCHIVO_XMLDSIG = "xmldsig-core-schema.xsd"

URLS_XSD_HACIENDA_V44 = {
    "MensajeHacienda_V4.4.xsd": "https://www.hacienda.go.cr/docs/MensajeHacienda_V4.4.xsd",
    "FacturaElectronica_V4.4.xsd": "https://www.hacienda.go.cr/docs/FacturaElectronica_V4.4.xsd",
    "MensajeReceptor_V4.4.xsd": "https://www.hacienda.go.cr/docs/MensajeReceptor_V4.4.xsd",
    "NotaCreditoElectronica_V4.4.xsd": "https://www.hacienda.go.cr/docs/NotaCreditoElectronica_V4.4.xsd",
    "NotaDebitoElectronica_V4.4.xsd": "https://www.hacienda.go.cr/docs/NotaDebitoElectronica_V4.4.xsd",
    "TiqueteElectronico_V4.4.xsd": "https://www.hacienda.go.cr/docs/TiqueteElectronico_V4.4.xsd",
    "FacturaElectronicaCompra_V4.4.xsd": "https://www.hacienda.go.cr/docs/FacturaElectronicaCompra_V4.4.xsd",
    "FacturaElectronicaExportacion_V4.4.xsd": "https://www.hacienda.go.cr/docs/FacturaElectronicaExportacion_V4.4.xsd",
    "ReciboElectronicoPago_V4.4.xsd": "https://www.hacienda.go.cr/docs/ReciboElectronicoPago_V4.4.xsd",
}

AGENTE = "AE360-FE-Odoo/1.0 (sincronización XSD Hacienda CR; +https://ae360.pro)"


def _descargar(url: str, destino: str, timeout: int = 120) -> None:
    solicitud = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(solicitud, timeout=timeout) as respuesta:
        contenido = respuesta.read()
    directorio = os.path.dirname(destino)
    if directorio:
        os.makedirs(directorio, exist_ok=True)
    with open(destino, "wb") as salida:
        salida.write(contenido)


def sincronizar_todos_los_esquemas_v44() -> dict[str, str]:
    """
    Descarga xmldsig-core-schema.xsd y todos los XSD v4.4 de Hacienda.

    Devuelve dict nombre_archivo → ruta guardada.
    """
    base = xsd_paths.directorio_escritura_sincronizacion_xsd()
    ruta_xmlsig = os.path.join(base, NOMBRE_ARCHIVO_XMLDSIG)
    directorio_v44 = os.path.join(base, "xsd", "v4.4")
    os.makedirs(directorio_v44, exist_ok=True)

    resultado: dict[str, str] = {}

    _descargar(URL_XMLDSIG_W3C, ruta_xmlsig)
    resultado[NOMBRE_ARCHIVO_XMLDSIG] = ruta_xmlsig

    errores: list[str] = []
    for nombre, url in URLS_XSD_HACIENDA_V44.items():
        destino = os.path.join(directorio_v44, nombre)
        try:
            _descargar(url, destino)
            resultado[nombre] = destino
        except (urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
            errores.append(f"{nombre}: {exc}")

    if errores:
        raise RuntimeError("Fallos descargando XSD:\n" + "\n".join(errores))

    try:
        from . import xsd_validator

        xsd_validator._cargar_xml_schema.cache_clear()
    except Exception:  # noqa: BLE001
        pass

    return resultado
