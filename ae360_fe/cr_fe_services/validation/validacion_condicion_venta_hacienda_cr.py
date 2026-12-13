# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — CondicionVenta (note 5, p. 24)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_texto,
    _nombre_local,
    mapeo_raiz_a_tipo_documento,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_CODIGOS_CONDICION_VENTA = frozenset(
    {"01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12", "13", "14", "15", "99"}
)
_COND_CAMPO_OTROS: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_CAMPO_PLAZO: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}


def _validar_condicion_venta_otros(hijos_raiz: dict[str, str], tipo_doc: str, condicion: str) -> None:
    campo = "CondicionVentaOtros"
    cond_campo = _COND_CAMPO_OTROS[tipo_doc]
    presente = campo in hijos_raiz
    valor = hijos_raiz.get(campo, "")

    if cond_campo == 4:
        if presente:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «%(field)s» must not be present (condition 4: not applicable).")
                % {"doc": tipo_doc, "field": campo}
            )
        return

    if condicion == "99":
        if not valor:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «%(field)s» is mandatory when «CondicionVenta» is '99'.")
                % {"doc": tipo_doc, "field": campo}
            )
        if not (5 <= len(valor) <= 100):
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «%(field)s» must be between 5 and 100 characters.") % {"doc": tipo_doc, "field": campo}
            )
        return

    if presente:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(field)s» only applies when «CondicionVenta» is '99'.") % {"doc": tipo_doc, "field": campo}
        )


def _validar_plazo_credito(hijos_raiz: dict[str, str], tipo_doc: str, condicion: str) -> None:
    campo = "PlazoCredito"
    cond_campo = _COND_CAMPO_PLAZO[tipo_doc]
    presente = campo in hijos_raiz
    valor = hijos_raiz.get(campo, "")

    if cond_campo == 4:
        if presente:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «%(field)s» must not be present (condition 4: not applicable).")
                % {"doc": tipo_doc, "field": campo}
            )
        return

    requiere = condicion in {"02", "10"}
    if requiere and not valor:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(field)s» is mandatory when «CondicionVenta» is '02' or '10'.")
            % {"doc": tipo_doc, "field": campo}
        )
    if not requiere and presente:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(field)s» only applies when «CondicionVenta» is '02' or '10'.")
            % {"doc": tipo_doc, "field": campo}
        )
    if not valor:
        return

    if not valor.isdigit():
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(field)s» must be numeric with up to 5 digits.") % {"doc": tipo_doc, "field": campo}
        )
    if len(valor) > 5:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(field)s» must have at most 5 digits.") % {"doc": tipo_doc, "field": campo}
        )
    if int(valor) <= 0:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(field)s» must be greater than zero.") % {"doc": tipo_doc, "field": campo}
        )


def aplicar_validacion_condicion_venta_v44(raiz: _Element) -> None:
    """
    Validates CondicionVenta:
    - Mandatory for all document types in this family.
    - Must use note 5 codes.
    - Codes 09 and 11: exclusive to REP.
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    hijos_raiz = _hijos_directos_texto(raiz)
    condicion = hijos_raiz.get("CondicionVenta", "")
    if not condicion:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «CondicionVenta» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if condicion not in _CODIGOS_CONDICION_VENTA:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «CondicionVenta» must use a valid note 5 code (received: %(val)r).")
            % {"doc": tipo_doc, "val": condicion}
        )

    if tipo_doc != "REP" and condicion in {"09", "11"}:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «CondicionVenta» code %(code)s is exclusive to electronic payment receipts (REP)."
            )
            % {"doc": tipo_doc, "code": condicion}
        )
    if tipo_doc == "REP" and condicion not in {"09", "11"}:
        raise ErrorValidacionReglasHacienda(
            _("[REP] «CondicionVenta» only allows codes 09 or 11 per note 5.")
        )

    _validar_condicion_venta_otros(hijos_raiz, tipo_doc, condicion)
    _validar_plazo_credito(hijos_raiz, tipo_doc, condicion)
