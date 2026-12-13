# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Receptor/Ubicacion (p. 23, note 14)."""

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

_COND_UBICACION_RECEPTOR: dict[str, int] = {
    "FE": 2,
    "FEE": 4,
    "FEC": 2,
    "TE": 3,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_PROVINCIA_RECEPTOR: dict[str, int] = {
    "FE": 1,
    "FEE": 4,
    "FEC": 1,
    "TE": 1,
    "NC": 1,
    "ND": 1,
    "REP": 4,
}
_COND_CANTON_RECEPTOR: dict[str, int] = {
    "FE": 1,
    "FEE": 4,
    "FEC": 1,
    "TE": 1,
    "NC": 1,
    "ND": 1,
    "REP": 4,
}
_COND_DISTRITO_RECEPTOR: dict[str, int] = {
    "FE": 1,
    "FEE": 4,
    "FEC": 1,
    "TE": 1,
    "NC": 1,
    "ND": 1,
    "REP": 4,
}
_COND_BARRIO_RECEPTOR: dict[str, int] = {
    "FE": 3,
    "FEE": 4,
    "FEC": 3,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_OTRAS_SENAS_RECEPTOR: dict[str, int] = {
    "FE": 1,
    "FEE": 4,
    "FEC": 1,
    "TE": 1,
    "NC": 1,
    "ND": 1,
    "REP": 4,
}
_RE_SOLO_DIGITOS = re.compile(r"^\d+$")


def _obtener_tipo_id_receptor(raiz: _Element) -> str:
    receptor = _primer_hijo_elemento(raiz, "Receptor")
    if receptor is None:
        return ""
    identificacion = _primer_hijo_elemento(receptor, "Identificacion")
    if identificacion is None:
        return ""
    return _hijos_directos_texto(identificacion).get("Tipo", "")


def aplicar_validacion_ubicacion_receptor_v44(raiz: _Element) -> None:
    """
    Validates Receptor/Ubicacion, Provincia, Canton, etc. per table p.23.

    Note 14: province/canton/district codes follow catalog «Codificacionubicacion_V4.4»;
    here we validate numeric format and length only.
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    receptor = _primer_hijo_elemento(raiz, "Receptor")
    if receptor is None:
        return

    ubicacion = _primer_hijo_elemento(receptor, "Ubicacion")
    tipo_id_receptor = _obtener_tipo_id_receptor(raiz)

    if tipo_id_receptor == "05":
        if ubicacion is not None:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/Ubicacion» does not apply when «Receptor/Identificacion/Tipo» is '05'.")
                % {"doc": tipo_doc}
            )
        return

    cond_ubicacion = _COND_UBICACION_RECEPTOR[tipo_doc]
    if cond_ubicacion == 4:
        if ubicacion is not None:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/Ubicacion» must not be present (condition 4: not applicable).")
                % {"doc": tipo_doc}
            )
        return
    if cond_ubicacion == 1 and ubicacion is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if ubicacion is None:
        return

    hijos = _hijos_directos_texto(ubicacion)
    provincia = hijos.get("Provincia", "")
    cond_provincia = _COND_PROVINCIA_RECEPTOR[tipo_doc]
    if cond_provincia == 1 and not provincia:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Provincia» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if provincia and (len(provincia) != 1 or not _RE_SOLO_DIGITOS.fullmatch(provincia)):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Provincia» must be 1 digit.") % {"doc": tipo_doc}
        )

    canton = hijos.get("Canton", "")
    cond_canton = _COND_CANTON_RECEPTOR[tipo_doc]
    if cond_canton == 1 and not canton:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Canton» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if canton and (len(canton) != 2 or not _RE_SOLO_DIGITOS.fullmatch(canton)):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Canton» must be 2 digits.") % {"doc": tipo_doc}
        )

    distrito = hijos.get("Distrito", "")
    cond_distrito = _COND_DISTRITO_RECEPTOR[tipo_doc]
    if cond_distrito == 1 and not distrito:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Distrito» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if distrito and (len(distrito) != 2 or not _RE_SOLO_DIGITOS.fullmatch(distrito)):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Distrito» must be 2 digits.") % {"doc": tipo_doc}
        )

    barrio = hijos.get("Barrio", "")
    cond_barrio = _COND_BARRIO_RECEPTOR[tipo_doc]
    if cond_barrio == 4 and barrio:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/Barrio» must not be present (condition 4: not applicable).")
            % {"doc": tipo_doc}
        )
    if cond_barrio in (2, 3) and barrio:
        if not (5 <= len(barrio) <= 50):
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/Ubicacion/Barrio» must be between 5 and 50 characters.") % {"doc": tipo_doc}
            )

    otras_senas = hijos.get("OtrasSenas", "")
    cond_otras_senas = _COND_OTRAS_SENAS_RECEPTOR[tipo_doc]
    if cond_otras_senas == 1 and not otras_senas:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/OtrasSenas» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )
    if cond_otras_senas == 4 and otras_senas:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/OtrasSenas» must not be present (condition 4: not applicable).")
            % {"doc": tipo_doc}
        )
    if otras_senas and not (5 <= len(otras_senas) <= 160):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Ubicacion/OtrasSenas» must be between 5 and 160 characters.") % {"doc": tipo_doc}
        )
