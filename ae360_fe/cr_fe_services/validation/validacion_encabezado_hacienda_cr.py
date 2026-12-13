# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — header: Clave, ProveedorSistemas, CodigoActividad."""

from __future__ import annotations

import re
from collections.abc import Callable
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

_condicion_actividad_emisor: dict[str, int] = {
    "FE": 1, "FEE": 1, "FEC": 3, "TE": 1, "NC": 2, "ND": 2, "REP": 4,
}
_condicion_actividad_receptor: dict[str, int] = {
    "FE": 2, "FEE": 4, "FEC": 1, "TE": 4, "NC": 2, "ND": 2, "REP": 4,
}

_re_clave = re.compile(r"^[a-zA-Z0-9]{50}$")
_re_actividad = re.compile(r"^[0-9]{4,6}(\.[0-9]+)?$")

_MsgFn = Callable[[str, str, str], str]


def _exigir_formato(
    etiqueta: str,
    texto: str,
    tipo: str,
    validador,
    mensaje_si_invalido: _MsgFn,
) -> None:
    if not validador(texto):
        raise ErrorValidacionReglasHacienda(mensaje_si_invalido(etiqueta, texto, tipo))


def _validar_segun_condicion(
    etiqueta: str,
    hijos: dict[str, str],
    tipo: str,
    condicion: int,
    validador,
    mensaje_si_invalido: _MsgFn,
) -> None:
    presente = etiqueta in hijos
    texto = hijos.get(etiqueta, "")
    if condicion == 4:
        if presente:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «%(tag)s» must not be present (condition 4: field not applicable).")
                % {"doc": tipo, "tag": etiqueta}
            )
    elif condicion == 1:
        if not presente or not texto:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «%(tag)s» is missing or empty (condition 1: mandatory).")
                % {"doc": tipo, "tag": etiqueta}
            )
        _exigir_formato(etiqueta, texto, tipo, validador, mensaje_si_invalido)
    elif condicion in (2, 3):
        if presente:
            if not texto:
                raise ErrorValidacionReglasHacienda(
                    _("[%(doc)s] «%(tag)s» cannot be empty when the element is present.")
                    % {"doc": tipo, "tag": etiqueta}
                )
            _exigir_formato(etiqueta, texto, tipo, validador, mensaje_si_invalido)


def _msg_clave_invalida(etiqueta: str, texto: str, tipo: str) -> str:
    return (
        _("[%(doc)s] «%(tag)s» must be exactly 50 alphanumeric characters (received: %(val)r).")
        % {"doc": tipo, "tag": etiqueta, "val": texto}
    )


def _msg_proveedor_invalido(etiqueta: str, texto: str, tipo: str) -> str:
    return (
        _("[%(doc)s] «%(tag)s» must be between 1 and 20 characters (received: %(val)r).")
        % {"doc": tipo, "tag": etiqueta, "val": texto}
    )


def _msg_actividad_invalida(etiqueta: str, texto: str, tipo: str) -> str:
    return (
        _("[%(doc)s] «%(tag)s» must be a valid TRIBU activity code (e.g. 4530.0 or 6 digits) (received: %(val)r).")
        % {"doc": tipo, "tag": etiqueta, "val": texto}
    )


def aplicar_validacion_encabezado_tabla_v44(raiz: _Element) -> None:
    """
    Validates Clave, ProveedorSistemas, CodigoActividadEmisor, CodigoActividadReceptor
    per Hacienda v4.4 condition table.
    """
    tipo = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo:
        return
    hijos = _hijos_directos_texto(raiz)

    _validar_segun_condicion("Clave", hijos, tipo, 1, lambda t: bool(_re_clave.fullmatch(t)), _msg_clave_invalida)
    _validar_segun_condicion(
        "ProveedorSistemas",
        hijos,
        tipo,
        1,
        lambda t: bool(t) and len(t) <= 20,
        _msg_proveedor_invalido,
    )

    validador_act = lambda t: bool(_re_actividad.fullmatch(t))
    _validar_segun_condicion(
        "CodigoActividadEmisor",
        hijos,
        tipo,
        _condicion_actividad_emisor[tipo],
        validador_act,
        _msg_actividad_invalida,
    )
    _validar_segun_condicion(
        "CodigoActividadReceptor",
        hijos,
        tipo,
        _condicion_actividad_receptor[tipo],
        validador_act,
        _msg_actividad_invalida,
    )


raices_comprobante_encabezado_v44: frozenset[str] = frozenset(mapeo_raiz_a_tipo_documento.keys())
