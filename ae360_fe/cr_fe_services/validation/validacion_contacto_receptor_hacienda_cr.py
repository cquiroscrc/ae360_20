# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Receptor contact (p. 24)."""

from __future__ import annotations

import re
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

if TYPE_CHECKING:
    from lxml.etree import _Element

_COND_OTRAS_SENAS_EXTRANJERO_RECEPTOR: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 4,
    "TE": 3,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_TELEFONO_RECEPTOR: dict[str, int] = {
    "FE": 3,
    "FEE": 3,
    "FEC": 3,
    "TE": 3,
    "NC": 3,
    "ND": 3,
    "REP": 4,
}
_COND_CORREO_RECEPTOR: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 2,
}

_RE_DIGITOS = re.compile(r"^\d+$")
_RE_CORREO = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _obtener_tipo_id_receptor(raiz: _Element) -> str:
    receptor = _primer_hijo_elemento(raiz, "Receptor")
    if receptor is None:
        return ""
    identificacion = _primer_hijo_elemento(receptor, "Identificacion")
    if identificacion is None:
        return ""
    return _hijos_directos_texto(identificacion).get("Tipo", "")


def _validar_otras_senas_extranjero(receptor: _Element, tipo_doc: str, tipo_id_receptor: str) -> None:
    hijos = _hijos_directos_texto(receptor)
    campo = "OtrasSenasExtranjero"
    valor = hijos.get(campo, "")
    presente = campo in hijos
    cond = _COND_OTRAS_SENAS_EXTRANJERO_RECEPTOR[tipo_doc]

    if cond == 4:
        if presente:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/%(field)s» must not be present (condition 4: not applicable).")
                % {"doc": tipo_doc, "field": campo}
            )
        return

    if tipo_id_receptor == "05":
        if not valor:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/%(field)s» is mandatory when «Receptor/Identificacion/Tipo» is '05'.")
                % {"doc": tipo_doc, "field": campo}
            )
        if not (5 <= len(valor) <= 300):
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/%(field)s» must be between 5 and 300 characters.")
                % {"doc": tipo_doc, "field": campo}
            )
    elif presente:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Receptor/%(field)s» only applies when the receiver identification type is '05'."
            )
            % {"doc": tipo_doc, "field": campo}
        )


def _validar_telefono_receptor(receptor: _Element, tipo_doc: str) -> None:
    telefonos = _hijos_directos_por_nombre(receptor, "Telefono")
    cond = _COND_TELEFONO_RECEPTOR[tipo_doc]
    if cond == 4 and telefonos:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Telefono» must not be present (condition 4: not applicable).")
            % {"doc": tipo_doc}
        )
    if not telefonos:
        return

    telefono = telefonos[0]
    hijos = _hijos_directos_texto(telefono)
    codigo_pais = hijos.get("CodigoPais", "")
    if not codigo_pais or not _RE_DIGITOS.fullmatch(codigo_pais) or not (1 <= len(codigo_pais) <= 3):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Telefono/CodigoPais» must be between 1 and 3 digits.") % {"doc": tipo_doc}
        )

    numero = hijos.get("NumTelefono", "")
    if not numero or not _RE_DIGITOS.fullmatch(numero):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Receptor/Telefono/NumTelefono» must be numeric.") % {"doc": tipo_doc}
        )
    if not (len(numero) == 3 and numero == "911") and not (8 <= len(numero) <= 20):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Receptor/Telefono/NumTelefono» must have 8 to 20 digits "
                "(except special number 911)."
            )
            % {"doc": tipo_doc}
        )


def _validar_correo_receptor(receptor: _Element, tipo_doc: str) -> None:
    correos = [((nodo.text or "").strip()) for nodo in _hijos_directos_por_nombre(receptor, "CorreoElectronico")]
    cond = _COND_CORREO_RECEPTOR[tipo_doc]
    if cond == 2 and not correos:
        return
    for correo in correos:
        if not correo:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/CorreoElectronico» cannot be empty.") % {"doc": tipo_doc}
            )
        if len(correo) > 160:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/CorreoElectronico» exceeds 160 characters.") % {"doc": tipo_doc}
            )
        if not _RE_CORREO.fullmatch(correo):
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Receptor/CorreoElectronico» is not a valid email address (%(val)r).")
                % {"doc": tipo_doc, "val": correo}
            )


def aplicar_validacion_contacto_receptor_v44(raiz: _Element) -> None:
    """Validates Receptor OtrasSenasExtranjero, Telefono, and CorreoElectronico."""
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    receptor = _primer_hijo_elemento(raiz, "Receptor")
    if receptor is None:
        return

    tipo_id_receptor = _obtener_tipo_id_receptor(raiz)
    _validar_otras_senas_extranjero(receptor, tipo_doc, tipo_id_receptor)
    _validar_telefono_receptor(receptor, tipo_doc)
    _validar_correo_receptor(receptor, tipo_doc)
