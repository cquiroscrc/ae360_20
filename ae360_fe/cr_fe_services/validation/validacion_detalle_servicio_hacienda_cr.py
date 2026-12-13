# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — DetalleServicio / LineaDetalle (annex p. 26)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from . import catalogos_fe_hacienda_cr as cat_fe
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
    _nombre_local,
    mapeo_raiz_a_tipo_documento,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_COND_DETALLE_SERVICIO: dict[str, int] = {
    "FE": 2,
    "FEE": 1,
    "FEC": 1,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 1,
}
_COND_PARTIDA_ARANCELARIA: dict[str, int] = {
    "FE": 4,
    "FEE": 2,
    "FEC": 4,
    "TE": 4,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_CODIGO_CABYS: dict[str, int] = {
    "FE": 1,
    "FEE": 1,
    "FEC": 1,
    "TE": 1,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}

def _obtener_codigos_otros_cargos(raiz: _Element) -> set[str]:
    codigos: set[str] = set()
    for nodo in _hijos_directos_por_nombre(raiz, "OtrosCargos"):
        codigo = _hijos_directos_texto(nodo).get("TipoDocumentoOC", "").strip()
        if codigo:
            codigos.add(codigo)
    return codigos


def _validar_linea_detalle(
    linea: _Element,
    tipo_doc: str,
    indice: int,
) -> None:
    hijos = _hijos_directos_texto(linea)

    numero = hijos.get("NumeroLinea", "")
    if not numero:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/NumeroLinea» is missing.")
            % {"doc": tipo_doc, "i": indice}
        )
    if not numero.isdigit():
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/NumeroLinea» must be a positive integer.")
            % {"doc": tipo_doc, "i": indice}
        )
    valor_numero = int(numero)
    if valor_numero < 1 or valor_numero > 1000:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/NumeroLinea» must be between 1 and 1000.")
            % {"doc": tipo_doc, "i": indice}
        )

    partida = hijos.get("PartidaArancelaria", "")
    cond_partida = _COND_PARTIDA_ARANCELARIA[tipo_doc]
    if cond_partida == 4 and partida:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «PartidaArancelaria» does not apply to this document type.") % {"doc": tipo_doc}
        )
    if cond_partida in (2, 3) and partida and len(partida) != 12:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «PartidaArancelaria» must have 12 characters when present.") % {"doc": tipo_doc}
        )

    cabys = hijos.get("CodigoCABYS", "")
    cond_cabys = _COND_CODIGO_CABYS[tipo_doc]
    if cond_cabys == 4 and cabys:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «CodigoCABYS» does not apply to this document type.") % {"doc": tipo_doc}
        )
    if cond_cabys == 1 and not cabys:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «CodigoCABYS» is mandatory on each detail line.") % {"doc": tipo_doc}
        )
    if cabys and len(cabys) != 13:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «CodigoCABYS» must have 13 characters.") % {"doc": tipo_doc}
        )

    cabys_limpio = (cabys or "").strip()
    if cabys_limpio and len(cabys_limpio) == 13 and cabys_limpio.isdigit():
        from .contexto_validacion_fe_v44 import obtener_contexto_validacion_fe_v44

        try:
            ctx = obtener_contexto_validacion_fe_v44()
        except RuntimeError as exc:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] FE validation context (Odoo) is required to check «CodigoCABYS» "
                    "against the local catalog (note 17 / BCCR)."
                )
                % {"doc": tipo_doc}
            ) from exc
        if not ctx.cabys_esta_en_catalogo_local(cabys_limpio):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «CodigoCABYS» %(cab)s is not in the local CABYS catalog "
                    "(sync from BCCR; note 17)."
                )
                % {"doc": tipo_doc, "cab": cabys_limpio}
            )


def aplicar_validacion_detalle_servicio_v44(raiz: _Element) -> None:
    """Validates DetalleServicio and LineaDetalle fields per annex p. 26."""
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    nodos_detalle = _hijos_directos_por_nombre(raiz, "DetalleServicio")
    detalle = nodos_detalle[0] if nodos_detalle else None
    cond_detalle = _COND_DETALLE_SERVICIO[tipo_doc]

    if detalle is None and cond_detalle == 1:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio» is missing (condition 1: mandatory).") % {"doc": tipo_doc}
        )

    if detalle is None and tipo_doc in {"FE", "TE", "NC", "ND"}:
        codigos_otros_cargos = _obtener_codigos_otros_cargos(raiz)
        if not codigos_otros_cargos:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «DetalleServicio» is required when no qualifying «OtrosCargos» are present.")
                % {"doc": tipo_doc}
            )
        if not codigos_otros_cargos.issubset(cat_fe.CODIGOS_TIPO_DOCUMENTO_OC_OMITEN_DETALLE_SERVICIO_FE_CR):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio» is required when «OtrosCargos» uses codes outside %(allowed)s."
                )
                % {
                    "doc": tipo_doc,
                    "allowed": sorted(cat_fe.CODIGOS_TIPO_DOCUMENTO_OC_OMITEN_DETALLE_SERVICIO_FE_CR),
                }
            )
        return

    if detalle is None:
        return

    lineas = _hijos_directos_por_nombre(detalle, "LineaDetalle")
    if not lineas:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio» must contain at least one «LineaDetalle».") % {"doc": tipo_doc}
        )
    if len(lineas) > 1000:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio» cannot exceed 1000 lines.") % {"doc": tipo_doc}
        )

    for indice, linea in enumerate(lineas, start=1):
        _validar_linea_detalle(linea, tipo_doc, indice)


def listar_lineas_detalle_servicio_por_raiz(raiz: _Element) -> tuple[str | None, list[_Element]]:
    """
    Returns (document_type, lines).

    If there is no «DetalleServicio» or root is unmapped, ``lines`` is empty.
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return None, []
    nodos_detalle = _hijos_directos_por_nombre(raiz, "DetalleServicio")
    if not nodos_detalle:
        return tipo_doc, []
    return tipo_doc, _hijos_directos_por_nombre(nodos_detalle[0], "LineaDetalle")
