# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Emisor node and direct children (technical note pp. 19–20)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_texto,
    _nombre_local,
    _primer_hijo_elemento,
    mapeo_raiz_a_tipo_documento,
)
from .validacion_numero_identificacion_hacienda_cr import validar_numero_por_tipo_identificacion

if TYPE_CHECKING:
    from lxml.etree import _Element

_TIPOS_ID_VALIDOS = frozenset({"01", "02", "03", "04", "05", "06"})
_TIPO_EXTRANJERO_NO_DOMICILIADO = "05"

_COND_REGISTRO_FISCAL: dict[str, int] = {
    "FE": 2, "FEE": 2, "FEC": 2, "TE": 2, "NC": 2, "ND": 2, "REP": 4,
}
_COND_NOMBRE_COMERCIAL: dict[str, int] = {
    "FE": 3, "FEE": 3, "FEC": 3, "TE": 3, "NC": 3, "ND": 3, "REP": 4,
}


def _validar_identificacion(nodo_id: _Element, tipo_doc: str) -> None:
    hijos = _hijos_directos_texto(nodo_id)

    tipo_id = hijos.get("Tipo", "")
    if not tipo_id:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Identificacion/Tipo» is missing (condition 1: mandatory).")
            % {"doc": tipo_doc}
        )
    if len(tipo_id) != 2 or tipo_id not in _TIPOS_ID_VALIDOS:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Emisor/Identificacion/Tipo» %(val)r is not a valid code "
                "(Hacienda note 4; allowed: %(allowed)s)."
            )
            % {"doc": tipo_doc, "val": tipo_id, "allowed": sorted(_TIPOS_ID_VALIDOS)}
        )
    if tipo_id == _TIPO_EXTRANJERO_NO_DOMICILIADO and tipo_doc != "FEC":
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Emisor/Identificacion/Tipo» code 05 (non-resident foreigner) "
                "is only allowed on electronic purchase invoices (FEC)."
            )
            % {"doc": tipo_doc}
        )

    numero = hijos.get("Numero", "")
    validar_numero_por_tipo_identificacion(numero, tipo_id, tipo_doc, prefijo_campo="Emisor")


def _validar_registro_fiscal(hijos_emisor: dict[str, str], tipo: str) -> None:
    cond = _COND_REGISTRO_FISCAL[tipo]
    presente = "RegistroFiscal8707" in hijos_emisor
    if cond == 4 and presente:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/RegistroFiscal8707» must not be present on this document type.")
            % {"doc": tipo}
        )
    if cond == 2 and presente:
        valor = hijos_emisor["RegistroFiscal8707"]
        if not valor.isdigit() or len(valor) > 12:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/RegistroFiscal8707» must be numeric with at most 12 digits (received: %(val)r).")
                % {"doc": tipo, "val": valor}
            )


def _validar_nombre_comercial(hijos_emisor: dict[str, str], tipo: str) -> None:
    cond = _COND_NOMBRE_COMERCIAL[tipo]
    presente = "NombreComercial" in hijos_emisor
    if cond == 4 and presente:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/NombreComercial» must not be present on this document type.")
            % {"doc": tipo}
        )
    if cond == 3 and presente:
        valor = hijos_emisor["NombreComercial"]
        n = len(valor)
        if n < 3 or n > 80:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/NombreComercial» must be between 3 and 80 characters (has %(n)s).")
                % {"doc": tipo, "n": n}
            )


def aplicar_validacion_emisor_v44(raiz: _Element) -> None:
    """
    Validates Emisor and direct children (condition 1 for applicable fields):
    Nombre (5–100), Identificacion/Tipo (note 4) + Numero (note 4),
    RegistroFiscal8707 (cond 2/4), NombreComercial (cond 3/4).
    """
    tipo = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo:
        return

    nodo_emisor = _primer_hijo_elemento(raiz, "Emisor")
    if nodo_emisor is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor» node is missing (condition 1: mandatory).") % {"doc": tipo}
        )

    hijos_emisor = _hijos_directos_texto(nodo_emisor)

    nombre = hijos_emisor.get("Nombre", "")
    if not nombre:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Nombre» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    n = len(nombre)
    if n < 5 or n > 100:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Nombre» must be between 5 and 100 characters (has %(n)s).")
            % {"doc": tipo, "n": n}
        )

    nodo_id = _primer_hijo_elemento(nodo_emisor, "Identificacion")
    if nodo_id is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Identificacion» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    _validar_identificacion(nodo_id, tipo)

    _validar_registro_fiscal(hijos_emisor, tipo)
    _validar_nombre_comercial(hijos_emisor, tipo)
