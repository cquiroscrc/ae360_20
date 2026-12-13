# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — NumeroConsecutivo (condition 1, all document types)."""

from __future__ import annotations

import re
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

# 20-digit consecutive: branch(3) + terminal(5) + type(2) + number(10)
# Positions inside 50-char Clave: [21:41]
_POS_CONSECUTIVO_EN_CLAVE = slice(21, 41)
_POS_SUCURSAL = slice(0, 3)
_POS_TERMINAL = slice(3, 8)
_POS_TIPO_DOC = slice(8, 10)
_POS_NUMERO = slice(10, 20)
_POS_SITUACION_CLAVE = 41
_POS_SEGURIDAD_CLAVE = slice(42, 50)

_CODIGO_TIPO_DOC_ESPERADO: dict[str, str] = {
    "FE": "01",
    "ND": "02",
    "NC": "03",
    "TE": "04",
    "FEC": "08",
    "FEE": "09",
    "REP": "10",
}
_SITUACIONES_VALIDAS = frozenset({"1", "2", "3"})


def _validar_estructura_consecutivo(consecutivo: str, tipo_doc: str) -> None:
    sucursal = int(consecutivo[_POS_SUCURSAL])
    terminal = int(consecutivo[_POS_TERMINAL])
    tipo_consecutivo = consecutivo[_POS_TIPO_DOC]
    numero = int(consecutivo[_POS_NUMERO])

    if sucursal < 1:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «NumeroConsecutivo»: la sucursal (posiciones 1-3) debe ser mayor o igual a 001.")
            % {"doc": tipo_doc}
        )
    if terminal < 1:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «NumeroConsecutivo»: la terminal (posiciones 4-8) debe ser mayor o igual a 00001.")
            % {"doc": tipo_doc}
        )
    if numero < 1:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «NumeroConsecutivo»: el consecutivo (posiciones 11-20) debe iniciar en 1.")
            % {"doc": tipo_doc}
        )

    tipo_esperado = _CODIGO_TIPO_DOC_ESPERADO.get(tipo_doc)
    if tipo_esperado and tipo_consecutivo != tipo_esperado:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «NumeroConsecutivo»: el tipo de documento (posiciones 9-10) "
                "debe ser %(esp)s y se recibió %(rec)s."
            )
            % {"doc": tipo_doc, "esp": tipo_esperado, "rec": tipo_consecutivo}
        )


def aplicar_validacion_consecutivo_v44(raiz: _Element) -> None:
    """
    NumeroConsecutivo: condition 1 for all types.
    - Exactly 20 digits.
    - Must match the consecutive embedded in Clave (positions 21–40, note 4.1).
    """
    tipo = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo:
        return

    hijos = _hijos_directos_texto(raiz)
    consecutivo = hijos.get("NumeroConsecutivo", "")

    if not consecutivo:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «NumeroConsecutivo» es obligatorio (condición 1).") % {"doc": tipo}
        )
    if len(consecutivo) != 20 or not consecutivo.isdigit():
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «NumeroConsecutivo» debe tener exactamente 20 dígitos (recibido: %(val)r).")
            % {"doc": tipo, "val": consecutivo}
        )
    _validar_estructura_consecutivo(consecutivo, tipo)

    clave = hijos.get("Clave", "")
    if len(clave) == 50:
        if not re.fullmatch(r"[A-Za-z0-9]{50}", clave):
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Clave» debe tener 50 caracteres alfanuméricos.") % {"doc": tipo}
            )
        consecutivo_en_clave = clave[_POS_CONSECUTIVO_EN_CLAVE]
        if consecutivo_en_clave != consecutivo:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «NumeroConsecutivo» (%(num)s) no coincide con el consecutivo "
                    "incluido en «Clave» en las posiciones 21-40 (%(emb)s)."
                )
                % {"doc": tipo, "num": consecutivo, "emb": consecutivo_en_clave}
            )
        situacion = clave[_POS_SITUACION_CLAVE]
        if situacion not in _SITUACIONES_VALIDAS:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «Clave»: la situación (posición 42) debe ser 1, 2 o 3 "
                    "(normal, contingencia o sin internet)."
                )
                % {"doc": tipo}
            )
        codigo_seguridad = clave[_POS_SEGURIDAD_CLAVE]
        if len(codigo_seguridad) != 8 or not codigo_seguridad.isdigit():
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «Clave»: el código de seguridad (posiciones 43-50) debe tener 8 dígitos.")
                % {"doc": tipo}
            )
