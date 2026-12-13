# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Emisor/Ubicacion and sub-fields (technical note p. 21)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_texto,
    _nombre_local,
    _primer_hijo_elemento,
    mapeo_raiz_a_tipo_documento,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_COND_UBICACION: dict[str, int] = {
    "FE": 1, "FEE": 1, "FEC": 2, "TE": 1, "NC": 2, "ND": 2, "REP": 4,
}

_COND_BARRIO: dict[str, int] = {
    "FE": 3, "FEE": 3, "FEC": 3, "TE": 3, "NC": 2, "ND": 2, "REP": 4,
}

_RE_SOLO_DIGITOS = re.compile(r"^\d+$")


def _obtener_tipo_id_emisor(raiz: _Element) -> str:
    """Issuer Identificacion/Tipo for FEC+05 exception."""
    emisor = _primer_hijo_elemento(raiz, "Emisor")
    if emisor is None:
        return ""
    nodo_id = _primer_hijo_elemento(emisor, "Identificacion")
    if nodo_id is None:
        return ""
    return _hijos_directos_texto(nodo_id).get("Tipo", "")


def _validar_sub_campos_ubicacion(nodo_ub: _Element, tipo: str) -> None:
    hijos = _hijos_directos_texto(nodo_ub)

    provincia = hijos.get("Provincia", "")
    if not provincia:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/Provincia» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    if len(provincia) != 1 or not _RE_SOLO_DIGITOS.fullmatch(provincia):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/Provincia» must be 1 digit (received: %(val)r).") % {"doc": tipo, "val": provincia}
        )

    canton = hijos.get("Canton", "")
    if not canton:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/Canton» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    if len(canton) != 2 or not _RE_SOLO_DIGITOS.fullmatch(canton):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/Canton» must be 2 digits (received: %(val)r).") % {"doc": tipo, "val": canton}
        )

    distrito = hijos.get("Distrito", "")
    if not distrito:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/Distrito» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    if len(distrito) != 2 or not _RE_SOLO_DIGITOS.fullmatch(distrito):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/Distrito» must be 2 digits (received: %(val)r).") % {"doc": tipo, "val": distrito}
        )

    cond_barrio = _COND_BARRIO.get(tipo, 3)
    barrio = hijos.get("Barrio", "")
    if cond_barrio in (2, 3) and barrio:
        n = len(barrio)
        if n < 5 or n > 50:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/Ubicacion/Barrio» must be between 5 and 50 characters (has %(n)s).")
                % {"doc": tipo, "n": n}
            )

    otras = hijos.get("OtrasSenas", "")
    if not otras:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/OtrasSenas» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    n = len(otras)
    if n < 5 or n > 250:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion/OtrasSenas» must be between 5 and 250 characters (has %(n)s).")
            % {"doc": tipo, "n": n}
        )


def aplicar_validacion_ubicacion_emisor_v44(raiz: _Element) -> None:
    """
    Validates Emisor/Ubicacion per condition table (technical note p. 21).

    - REP: not applicable (condition 4).
    - FE, FEE, TE: mandatory (condition 1).
    - FEC: conditional (2); not required when issuer identification type is «05».
    - NC, ND: conditional (2); validates sub-fields when present.
    """
    tipo = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo:
        return

    nodo_emisor = _primer_hijo_elemento(raiz, "Emisor")
    if nodo_emisor is None:
        return

    nodo_ub = _primer_hijo_elemento(nodo_emisor, "Ubicacion")
    cond = _COND_UBICACION[tipo]

    if tipo == "FEC" and _obtener_tipo_id_emisor(raiz) == "05":
        cond = 3

    if cond == 4:
        if nodo_ub is not None:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/Ubicacion» must not be present on this document type.") % {"doc": tipo}
            )
        return

    if cond == 1 and nodo_ub is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Ubicacion» is missing (condition 1: mandatory).") % {"doc": tipo}
        )

    if nodo_ub is not None:
        _validar_sub_campos_ubicacion(nodo_ub, tipo)
