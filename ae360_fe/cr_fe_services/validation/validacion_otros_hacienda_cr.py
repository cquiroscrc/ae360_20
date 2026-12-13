# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — «Otros» (uso comercial, no tributario; p. 59)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _nombre_local,
    mapeo_raiz_a_tipo_documento,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_COND_OTROS: dict[str, int] = {
    "FE": 3,
    "FEE": 3,
    "FEC": 3,
    "TE": 3,
    "NC": 3,
    "ND": 3,
    "REP": 4,
}


def _validar_texto_otro(path: str, valor: str) -> None:
    texto = (valor or "").strip()
    if not texto:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s no puede ir vacío cuando el nodo está presente.") % {"path": path}
        )
    if len(texto) > 500:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s permite como máximo 500 caracteres.") % {"path": path}
        )


def aplicar_validacion_otros_v44(raiz: _Element) -> None:
    """
    Valida «Otros/OtroTexto» y «Otros/OtroContenido» (p. 59).

    En REP la condición es 4 (el nodo no aplica y no debe venir). En FE/FEE/FEC/TE/NC/ND la condición es 3.
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return
    nodos_otros = _hijos_directos_por_nombre(raiz, "Otros")
    cond = _COND_OTROS[tipo_doc]
    if cond == 4 and nodos_otros:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «Otros» no debe presentarse (condición 4: no aplica).")
            % {"doc": tipo_doc}
        )
    for i, otros in enumerate(nodos_otros, start=1):
        for j, nodo_txt in enumerate(_hijos_directos_por_nombre(otros, "OtroTexto"), start=1):
            _validar_texto_otro(f"[{tipo_doc}] «Otros[{i}]/OtroTexto[{j}]»", nodo_txt.text or "")
        for j, nodo_txt in enumerate(_hijos_directos_por_nombre(otros, "OtroContenido"), start=1):
            _validar_texto_otro(f"[{tipo_doc}] «Otros[{i}]/OtroContenido[{j}]»", nodo_txt.text or "")
