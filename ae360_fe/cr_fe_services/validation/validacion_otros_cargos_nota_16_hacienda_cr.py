# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — «OtrosCargos» / «TipoDocumentoOC» (Nota 16)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
    _nombre_local,
    mapeo_raiz_a_tipo_documento,
)
from .contexto_validacion_fe_v44 import tipo_documento_oc_nota_16_valido

if TYPE_CHECKING:
    from lxml.etree import _Element

_MAX_DETALLE_OC = 160
_MIN_TIPO_DOCUMENTO_OTROS = 5
_MAX_TIPO_DOCUMENTO_OTROS = 100
_MAX_MONTO_CARGO = Decimal("9999999999999.99999")


def aplicar_validacion_otros_cargos_nota_16_v44(raiz: _Element) -> None:
    """Valida nodos «OtrosCargos» frente a Nota 16 y tipos monetarios básicos del XSD."""
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return
    nodos = _hijos_directos_por_nombre(raiz, "OtrosCargos")
    if not nodos:
        return
    for indice, nodo in enumerate(nodos, start=1):
        hx = _hijos_directos_texto(nodo)
        cod_oc = (hx.get("TipoDocumentoOC") or "").strip()
        if not cod_oc:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «OtrosCargos[%(i)s]/TipoDocumentoOC» is required (nota 16).")
                % {"doc": tipo_doc, "i": indice}
            )
        if not tipo_documento_oc_nota_16_valido(cod_oc):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «OtrosCargos[%(i)s]/TipoDocumentoOC» %(cod)s is not a valid code "
                    "(nota 16 / local catalog)."
                )
                % {"doc": tipo_doc, "i": indice, "cod": cod_oc}
            )
        if cod_oc == "99":
            otros_txt = (hx.get("TipoDocumentoOTROS") or hx.get("TipoDocumentoOTRO") or "").strip()
            lon = len(otros_txt)
            if lon < _MIN_TIPO_DOCUMENTO_OTROS or lon > _MAX_TIPO_DOCUMENTO_OTROS:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] With «TipoDocumentoOC» 99, «TipoDocumentoOTROS» (or «TipoDocumentoOTRO») "
                        "is mandatory (%(min)s–%(max)s chars; nota 16)."
                    )
                    % {"doc": tipo_doc, "min": _MIN_TIPO_DOCUMENTO_OTROS, "max": _MAX_TIPO_DOCUMENTO_OTROS}
                )
        detalle = hx.get("Detalle") or ""
        if len(detalle) > _MAX_DETALLE_OC:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «OtrosCargos[%(i)s]/Detalle» cannot exceed %(n)s characters."
                )
                % {"doc": tipo_doc, "i": indice, "n": _MAX_DETALLE_OC}
            )
        monto_txt = (hx.get("MontoCargo") or "").strip()
        if not monto_txt:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «OtrosCargos[%(i)s]/MontoCargo» is required.") % {"doc": tipo_doc, "i": indice}
            )
        try:
            monto = Decimal(monto_txt.replace(",", "."))
        except InvalidOperation as exc:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «OtrosCargos[%(i)s]/MontoCargo» must be a decimal amount.")
                % {"doc": tipo_doc, "i": indice}
            ) from exc
        if monto < 0 or monto > _MAX_MONTO_CARGO:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «OtrosCargos[%(i)s]/MontoCargo» is out of range (0 … %(max)s)."
                )
                % {"doc": tipo_doc, "i": indice, "max": _MAX_MONTO_CARGO}
            )
