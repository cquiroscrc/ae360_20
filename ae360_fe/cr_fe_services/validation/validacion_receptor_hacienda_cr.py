# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Receptor node and direct children (technical note pp. 22–23)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
    _nombre_local,
    _primer_hijo_elemento,
    mapeo_raiz_a_tipo_documento,
)
from .validacion_numero_identificacion_hacienda_cr import validar_numero_por_tipo_identificacion

if TYPE_CHECKING:
    from lxml.etree import _Element

_TIPOS_ID_RECEPTOR_VALIDOS = frozenset({"01", "02", "03", "04", "05", "06"})

_COND_RECEPTOR: dict[str, int] = {
    "FE": 1, "FEE": 2, "FEC": 1, "TE": 2, "NC": 2, "ND": 2, "REP": 1,
}
_COND_NOMBRE_RECEPTOR: dict[str, int] = {
    "FE": 1, "FEE": 1, "FEC": 1, "TE": 1, "NC": 1, "ND": 1, "REP": 1,
}
_COND_ID_RECEPTOR: dict[str, int] = {
    "FE": 1, "FEE": 1, "FEC": 1, "TE": 2, "NC": 2, "ND": 2, "REP": 1,
}
_COND_NOMBRE_COMERCIAL_RECEPTOR: dict[str, int] = {
    "FE": 3, "FEE": 3, "FEC": 3, "TE": 3, "NC": 3, "ND": 3, "REP": 4,
}


def _validar_tipo_receptor_05(raiz: _Element, tipo_doc: str, tipo_id: str) -> None:
    if tipo_id == "06":
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Receptor/Identificacion/Tipo» code 06 is not allowed on «Receptor»; "
                "omit the «Receptor» node on electronic tickets for final consumers."
            )
            % {"doc": tipo_doc}
        )
    if tipo_id != "05":
        return
    if tipo_doc in ("FEC", "REP"):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Receptor/Identificacion/Tipo» code 05 (non-resident foreigner) "
                "is not allowed on this document type."
            )
            % {"doc": tipo_doc}
        )
    if tipo_doc == "FE":
        condicion = (_hijos_directos_texto(raiz).get("CondicionVenta") or "").strip()
        if condicion != "12":
            raise ErrorValidacionReglasHacienda(
                _(
                    "[FE] «Receptor/Identificacion/Tipo» code 05 is only allowed when "
                    "«CondicionVenta» is '12' (non-nationalized merchandise sale)."
                )
            )
        if not _hijos_directos_por_nombre(raiz, "InformacionReferencia"):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[FE] When «Receptor/Identificacion/Tipo» is '05' and «CondicionVenta» is '12', "
                    "«InformacionReferencia» with supporting document data is mandatory."
                )
            )


def _validar_nombre_comercial_receptor(hijos: dict[str, str], tipo_doc: str) -> None:
    cond = _COND_NOMBRE_COMERCIAL_RECEPTOR[tipo_doc]
    presente = "NombreComercial" in hijos
    if cond == 4 and presente:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/NombreComercial» must not be present on this document type.")
            % {"doc": tipo_doc}
        )
    if cond == 3 and presente:
        valor = hijos["NombreComercial"]
        n = len(valor)
        if n < 3 or n > 80:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/NombreComercial» must be between 3 and 80 characters (has %(n)s).")
                % {"doc": tipo_doc, "n": n}
            )


def aplicar_validacion_receptor_v44(raiz: _Element) -> None:
    """
    Validates Receptor and direct children (Hacienda table pp. 22–23):
    Nombre (3–100), Identificacion/Tipo+Numero (note 4), NombreComercial (cond 3/4).

    «CorreoElectronico» on Receptor is validated in validacion_contacto_receptor (p. 24).
    When «Identificacion» is present on optional Receptor (TE cond 2), «Numero» is still validated.
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    cond_receptor = _COND_RECEPTOR[tipo_doc]
    receptor = _primer_hijo_elemento(raiz, "Receptor")
    if cond_receptor == 1 and receptor is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor» node is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if receptor is None:
        return

    hijos = _hijos_directos_texto(receptor)

    nombre = hijos.get("Nombre", "")
    if _COND_NOMBRE_RECEPTOR[tipo_doc] == 1 and not nombre:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Nombre» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if nombre:
        n = len(nombre)
        if n < 3 or n > 100:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/Nombre» must be between 3 and 100 characters (has %(n)s).")
                % {"doc": tipo_doc, "n": n}
            )

    cond_id = _COND_ID_RECEPTOR[tipo_doc]
    nodo_id = _primer_hijo_elemento(receptor, "Identificacion")
    if cond_id == 1 and nodo_id is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Identificacion» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if nodo_id is not None:
        hijos_id = _hijos_directos_texto(nodo_id)
        tipo_id = hijos_id.get("Tipo", "")
        if tipo_doc == "TE" and tipo_id == "06":
            raise ErrorValidacionReglasHacienda(
                _(
                    "[TE] «Receptor/Identificacion/Tipo» «06» is not allowed for electronic "
                    "tickets (Hacienda error -409). Omit the «Receptor» node for final consumers."
                )
            )
        if not tipo_id:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/Identificacion/Tipo» is missing.") % {"doc": tipo_doc}
            )
        if len(tipo_id) != 2 or tipo_id not in _TIPOS_ID_RECEPTOR_VALIDOS:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/Identificacion/Tipo» is invalid: %(val)r.")
                % {"doc": tipo_doc, "val": tipo_id}
            )
        _validar_tipo_receptor_05(raiz, tipo_doc, tipo_id)

        numero = hijos_id.get("Numero", "")
        validar_numero_por_tipo_identificacion(numero, tipo_id, tipo_doc, prefijo_campo="Receptor")

    _validar_nombre_comercial_receptor(hijos, tipo_doc)
