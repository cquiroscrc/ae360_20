# -*- coding: utf-8 -*-
"""Validación de XML FE contra esquemas XSD v4.4 descargados localmente."""

from __future__ import annotations

import logging
import os
from functools import lru_cache

from . import xsd_paths
from ..validation.contexto_validacion_fe_v44 import ContextoValidacionFeV44
from ..validation.validador_comprobante_v44 import (
    aplicar_todas_validaciones_hacienda_v44,
    raices_validacion_comprobante_v44,
)
from ..validation.validacion_mensaje_receptor_hacienda_cr import aplicar_validacion_mensaje_receptor_v44
from ..validation.validacion_mensaje_hacienda_hacienda_cr import aplicar_validacion_mensaje_hacienda_v44

_log = logging.getLogger(__name__)

# Raíz XML (nombre local) → archivo XSD en xsd/v4.4/
MAPA_RAIZ_ARCHIVO_XSD = {
    "FacturaElectronica": "FacturaElectronica_V4.4.xsd",
    "FacturaElectronicaCompra": "FacturaElectronicaCompra_V4.4.xsd",
    "FacturaElectronicaExportacion": "FacturaElectronicaExportacion_V4.4.xsd",
    "NotaCreditoElectronica": "NotaCreditoElectronica_V4.4.xsd",
    "NotaDebitoElectronica": "NotaDebitoElectronica_V4.4.xsd",
    "TiqueteElectronico": "TiqueteElectronico_V4.4.xsd",
    "ReciboElectronicoPago": "ReciboElectronicoPago_V4.4.xsd",
    "MensajeReceptor": "MensajeReceptor_V4.4.xsd",
    "MensajeHacienda": "MensajeHacienda_V4.4.xsd",
}


def directorio_xsd_v44() -> str:
    return xsd_paths.directorio_xsd_v44_resuelto()


def ruta_esquema_v44(nombre_archivo: str) -> str:
    return xsd_paths.ruta_esquema_v44_resuelta(nombre_archivo)


@lru_cache(maxsize=32)
def _cargar_xml_schema(ruta_absoluta: str):
    from lxml import etree

    with open(ruta_absoluta, "rb") as archivo:
        esquema_doc = etree.parse(archivo)
    return etree.XMLSchema(esquema_doc)


def etiqueta_raiz_xml(xml_bytes: bytes) -> str:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    raiz = etree.fromstring(xml_bytes, parser)
    return etree.QName(raiz).localname


def _documento_xml_lxml(xml_bytes: bytes):
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return etree.fromstring(xml_bytes, parser)


def _resolver_ruta_xsd(nombre_raiz: str, *, obligatorio: bool = True) -> str | None:
    nombre_xsd = MAPA_RAIZ_ARCHIVO_XSD.get(nombre_raiz)
    if not nombre_xsd:
        if obligatorio:
            raise ValueError(
                f"No hay esquema XSD v4.4 mapeado para la raíz XML «{nombre_raiz}»."
            )
        _log.debug("Validación XSD omitida: raíz «%s» sin mapeo.", nombre_raiz)
        return None
    ruta = ruta_esquema_v44(nombre_xsd)
    if not os.path.isfile(ruta):
        if obligatorio:
            raise FileNotFoundError(nombre_xsd)
        _log.debug("Validación XSD omitida: no existe %s.", ruta)
        return None
    return os.path.abspath(ruta)


def validar_esquema_xsd_comprobante_v44(
    xml_bytes: bytes,
    nombre_raiz: str,
    *,
    obligatorio: bool = True,
) -> None:
    """Valida la estructura XSD (incluye «Signature»). Usar sobre el XML ya firmado."""
    ruta = _resolver_ruta_xsd(nombre_raiz, obligatorio=obligatorio)
    if not ruta:
        return
    esquema = _cargar_xml_schema(ruta)
    documento = _documento_xml_lxml(xml_bytes)
    esquema.assertValid(documento)


def validar_reglas_hacienda_comprobante_v44(
    xml_bytes: bytes,
    nombre_raiz: str,
    *,
    contexto_validacion_fe: ContextoValidacionFeV44 | None = None,
) -> None:
    """Reglas de negocio Hacienda v4.4 (no exige firma). Usar antes de firmar."""
    documento = _documento_xml_lxml(xml_bytes)
    if nombre_raiz in raices_validacion_comprobante_v44:
        if contexto_validacion_fe is None:
            raise ValueError(
                f"Se requiere contexto_validacion_fe para validar reglas Hacienda de «{nombre_raiz}». "
                "Use ae360.fe.validacion.contexto.construir_contexto_validacion_fe_v44()."
            )
        aplicar_todas_validaciones_hacienda_v44(documento, contexto_validacion_fe)
        return
    if nombre_raiz == "MensajeReceptor":
        aplicar_validacion_mensaje_receptor_v44(documento)
        return
    if nombre_raiz == "MensajeHacienda":
        aplicar_validacion_mensaje_hacienda_v44(documento)


def validar_xml_contra_xsd_por_raiz(
    xml_bytes: bytes,
    nombre_raiz: str,
    *,
    obligatorio: bool = True,
    contexto_validacion_fe: ContextoValidacionFeV44 | None = None,
) -> None:
    """
    Valida ``xml_bytes`` con el XSD v4.4 correspondiente a ``nombre_raiz``.

    Si ``nombre_raiz`` es un comprobante con reglas de negocio (FE, TE, NC, …),
    ``contexto_validacion_fe`` es obligatorio (catálogo CABYS / forma farmacéutica en Odoo).

    :raises FileNotFoundError: si falta el archivo XSD y ``obligatorio`` es True.
    :raises lxml.etree.DocumentInvalid: si el XML no cumple el esquema.
    """
    validar_esquema_xsd_comprobante_v44(
        xml_bytes,
        nombre_raiz,
        obligatorio=obligatorio,
    )
    validar_reglas_hacienda_comprobante_v44(
        xml_bytes,
        nombre_raiz,
        contexto_validacion_fe=contexto_validacion_fe,
    )


def validar_xml_auto_por_contenido(
    xml_bytes: bytes,
    *,
    obligatorio: bool = True,
    contexto_validacion_fe: ContextoValidacionFeV44 | None = None,
) -> str:
    """Detecta la raíz y valida. Devuelve el nombre local de la raíz."""
    nombre_raiz = etiqueta_raiz_xml(xml_bytes)
    validar_xml_contra_xsd_por_raiz(
        xml_bytes,
        nombre_raiz,
        obligatorio=obligatorio,
        contexto_validacion_fe=contexto_validacion_fe,
    )
    return nombre_raiz
