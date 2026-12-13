# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Emisor contact (p. 22)."""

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

_COND_OTRAS_SENAS_EXTRANJERO: dict[str, int] = {
    "FE": 4,
    "FEE": 4,
    "FEC": 2,
    "TE": 4,
    "NC": 4,
    "ND": 4,
    "REP": 4,
}
_COND_TELEFONO: dict[str, int] = {
    "FE": 3,
    "FEE": 3,
    "FEC": 3,
    "TE": 3,
    "NC": 3,
    "ND": 3,
    "REP": 4,
}
_COND_CORREO: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 1,
    "NC": 2,
    "ND": 2,
    "REP": 1,
}

_RE_DIGITOS = re.compile(r"^\d+$")
_RE_CORREO = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _validar_otras_senas_extranjero(hijos_emisor: dict[str, str], tipo: str, tipo_id: str) -> None:
    etiqueta = "OtrasSenasExtranjero"
    valor = hijos_emisor.get(etiqueta, "")
    presente = etiqueta in hijos_emisor
    cond = _COND_OTRAS_SENAS_EXTRANJERO[tipo]

    if cond == 4:
        if presente:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/%(field)s» must not be present (condition 4: not applicable).")
                % {"doc": tipo, "field": etiqueta}
            )
        return

    if tipo == "FEC" and tipo_id == "05":
        if not valor:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/%(field)s» is mandatory when «Emisor/Identificacion/Tipo» is '05'.")
                % {"doc": tipo, "field": etiqueta}
            )
        n = len(valor)
        if n < 5 or n > 300:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Emisor/%(field)s» must be between 5 and 300 characters (has %(n)s).")
                % {"doc": tipo, "field": etiqueta, "n": n}
            )
    elif presente:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/%(field)s» only applies to FEC when issuer identification type is '05'.")
            % {"doc": tipo, "field": etiqueta}
        )


def _validar_telefono_emisor(nodo_emisor: _Element, tipo: str) -> None:
    telefonos = _hijos_directos_por_nombre(nodo_emisor, "Telefono")
    cond = _COND_TELEFONO[tipo]

    if cond == 4 and telefonos:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Telefono» must not be present (condition 4: not applicable).") % {"doc": tipo}
        )
    if not telefonos:
        return

    telefono = telefonos[0]
    hijos_tel = _hijos_directos_texto(telefono)
    codigo_pais = hijos_tel.get("CodigoPais", "")
    if not codigo_pais or not _RE_DIGITOS.fullmatch(codigo_pais) or not (1 <= len(codigo_pais) <= 3):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Telefono/CodigoPais» must be between 1 and 3 digits.") % {"doc": tipo}
        )

    numero = hijos_tel.get("NumTelefono", "")
    if not numero or not _RE_DIGITOS.fullmatch(numero):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/Telefono/NumTelefono» must be numeric.") % {"doc": tipo}
        )
    if not (len(numero) == 3 and numero == "911") and not (8 <= len(numero) <= 20):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «Emisor/Telefono/NumTelefono» must have 8 to 20 digits "
                "(except special number 911)."
            )
            % {"doc": tipo}
        )


def _validar_correo_emisor(nodo_emisor: _Element, tipo: str) -> None:
    correos = [((nodo.text or "").strip()) for nodo in _hijos_directos_por_nombre(nodo_emisor, "CorreoElectronico")]
    cond = _COND_CORREO[tipo]

    if cond == 1 and not correos:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Emisor/CorreoElectronico» is missing (condition 1: mandatory).") % {"doc": tipo}
        )
    if cond in (1, 2):
        for correo in correos:
            if not correo:
                raise ErrorValidacionReglasHacienda(
                    _("[%(doc)s] «Emisor/CorreoElectronico» cannot be empty.") % {"doc": tipo}
                )
            if len(correo) > 160:
                raise ErrorValidacionReglasHacienda(
                    _("[%(doc)s] «Emisor/CorreoElectronico» exceeds 160 characters.") % {"doc": tipo}
                )
            if not _RE_CORREO.fullmatch(correo):
                raise ErrorValidacionReglasHacienda(
                    _("[%(doc)s] «Emisor/CorreoElectronico» is not a valid email address (%(val)r).")
                    % {"doc": tipo, "val": correo}
                )


def aplicar_validacion_contacto_emisor_v44(raiz: _Element) -> None:
    """Validates Emisor OtrasSenasExtranjero, Telefono, and CorreoElectronico."""
    tipo = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo:
        return

    nodo_emisor = _primer_hijo_elemento(raiz, "Emisor")
    if nodo_emisor is None:
        return

    hijos_emisor = _hijos_directos_texto(nodo_emisor)
    nodo_identificacion = _primer_hijo_elemento(nodo_emisor, "Identificacion")
    tipo_id = ""
    if nodo_identificacion is not None:
        tipo_id = _hijos_directos_texto(nodo_identificacion).get("Tipo", "")

    _validar_otras_senas_extranjero(hijos_emisor, tipo, tipo_id)
    _validar_telefono_emisor(nodo_emisor, tipo)
    _validar_correo_emisor(nodo_emisor, tipo)
