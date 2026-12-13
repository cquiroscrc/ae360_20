# -*- coding: utf-8 -*-
"""Shared utilities and exception for Hacienda CR v4.4 business-rule validators."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lxml.etree import _Element

# XML v4.4 root → document type code (Hacienda technical note)
mapeo_raiz_a_tipo_documento: dict[str, str] = {
    "FacturaElectronica": "FE",
    "FacturaElectronicaExportacion": "FEE",
    "FacturaElectronicaCompra": "FEC",
    "TiqueteElectronico": "TE",
    "NotaCreditoElectronica": "NC",
    "NotaDebitoElectronica": "ND",
    "ReciboElectronicoPago": "REP",
}


class ErrorValidacionReglasHacienda(Exception):
    """XML passes XSD but fails Hacienda CR business rules."""


def _nombre_local(etiqueta_xml) -> str:
    from lxml.etree import QName

    return QName(etiqueta_xml).localname


def _hijos_directos_texto(raiz: _Element) -> dict[str, str]:
    """First occurrence of each direct child → stripped text."""
    salida: dict[str, str] = {}
    for hijo in raiz:
        local = _nombre_local(hijo)
        if local not in salida:
            salida[local] = (hijo.text or "").strip()
    return salida


def _primer_hijo_elemento(raiz: _Element, nombre: str) -> _Element | None:
    """First direct child whose local name equals ``nombre``."""
    for hijo in raiz:
        if _nombre_local(hijo) == nombre:
            return hijo
    return None


def _hijos_directos_por_nombre(raiz: _Element, nombre: str) -> list[_Element]:
    """All direct children whose local name equals ``nombre``."""
    return [hijo for hijo in raiz if _nombre_local(hijo) == nombre]
