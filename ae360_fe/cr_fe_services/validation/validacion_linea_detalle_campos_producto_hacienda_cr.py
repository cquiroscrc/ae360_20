# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — detail line: Cantidad, UnidadMedida, CodigoComercial (annex p. 27)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from .contexto_validacion_fe_v44 import (
    tipo_codigo_comercial_fe_codigo_valido,
    unidad_medida_fe_codigo_valido,
)
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz

if TYPE_CHECKING:
    from lxml.etree import _Element

_MAX_REPETICIONES_CODIGO_COMERCIAL = 5
_MAX_LONGITUD_CODIGO_COMERCIAL = 20
_MIN_LONGITUD_CODIGO_SURTIDO = 3
_MAX_ENTEROS_CANTIDAD = 13
_MAX_DECIMALES_CANTIDAD = 3


def _contar_digitos_enteros_y_decimales(valor: Decimal) -> tuple[int, int]:
    tupla = valor.as_tuple()
    if not tupla.digits:
        return 0, 0
    if tupla.exponent >= 0:
        digitos_enteros = len(tupla.digits) + tupla.exponent
        digitos_decimales = 0
    else:
        digitos_enteros = len(tupla.digits) + tupla.exponent
        digitos_decimales = -tupla.exponent
    return max(digitos_enteros, 0), digitos_decimales


def _linea_declara_surtido(linea: _Element) -> bool:
    nodos_surtido = _hijos_directos_por_nombre(linea, "DetalleSurtido")
    if not nodos_surtido:
        return False
    return any(len(list(nodo)) > 0 for nodo in nodos_surtido)


def _validar_cantidad_linea(
    texto_cantidad: str,
    tipo_doc: str,
    indice_linea: int,
) -> None:
    texto = (texto_cantidad or "").strip()
    if not texto:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Cantidad» is mandatory.")
            % {"doc": tipo_doc, "i": indice_linea}
        )
    try:
        cantidad = Decimal(texto)
    except InvalidOperation as exc:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Cantidad» is not a valid decimal.")
            % {"doc": tipo_doc, "i": indice_linea}
        ) from exc
    if not cantidad.is_finite():
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Cantidad» must be a finite number.")
            % {"doc": tipo_doc, "i": indice_linea}
        )
    if cantidad <= 0:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Cantidad» must be greater than zero.")
            % {"doc": tipo_doc, "i": indice_linea}
        )
    enteros, decimales = _contar_digitos_enteros_y_decimales(cantidad)
    if enteros > _MAX_ENTEROS_CANTIDAD or decimales > _MAX_DECIMALES_CANTIDAD:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Cantidad» exceeds %(max_i)s integer digits "
                "and %(max_d)s decimal places."
            )
            % {"doc": tipo_doc, "i": indice_linea, "max_i": _MAX_ENTEROS_CANTIDAD, "max_d": _MAX_DECIMALES_CANTIDAD}
        )


def _validar_unidad_medida_linea(
    texto_unidad: str,
    tipo_doc: str,
    indice_linea: int,
) -> None:
    codigo = (texto_unidad or "").strip()
    if not codigo:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/UnidadMedida» is mandatory.")
            % {"doc": tipo_doc, "i": indice_linea}
        )
    if not unidad_medida_fe_codigo_valido(codigo):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/UnidadMedida» «%(code)s» "
                "does not match a unit code configured in the system."
            )
            % {"doc": tipo_doc, "i": indice_linea, "code": codigo}
        )


def _validar_codigos_comerciales_linea(
    linea: _Element,
    tipo_doc: str,
    indice_linea: int,
    exige_reglas_surtido: bool,
) -> None:
    bloques = _hijos_directos_por_nombre(linea, "CodigoComercial")
    if len(bloques) > _MAX_REPETICIONES_CODIGO_COMERCIAL:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial» allows at most %(max)s occurrences."
            )
            % {"doc": tipo_doc, "i": indice_linea, "max": _MAX_REPETICIONES_CODIGO_COMERCIAL}
        )
    if exige_reglas_surtido and not bloques:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]» includes «DetalleSurtido»; "
                "at least one «CodigoComercial» is required (assortments / note 12)."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    for indice_bloque, bloque in enumerate(bloques, start=1):
        campos = _hijos_directos_texto(bloque)
        tipo_codigo = (campos.get("Tipo") or "").strip()
        codigo_producto = (campos.get("Codigo") or "").strip()
        if not tipo_codigo:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial[%(b)s]/Tipo» "
                    "is mandatory when «CodigoComercial» is present."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque}
            )
        if not tipo_codigo_comercial_fe_codigo_valido(tipo_codigo):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial[%(b)s]/Tipo» "
                    "«%(code)s» is not a valid code (note 12)."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque, "code": tipo_codigo}
            )
        if len(tipo_codigo) != 2:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial[%(b)s]/Tipo» "
                    "must be exactly 2 characters."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque}
            )
        if not codigo_producto:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial[%(b)s]/Codigo» "
                    "is mandatory when «CodigoComercial» is present."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque}
            )
        if len(codigo_producto) > _MAX_LONGITUD_CODIGO_COMERCIAL:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial[%(b)s]/Codigo» "
                    "cannot exceed %(max)s characters."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque, "max": _MAX_LONGITUD_CODIGO_COMERCIAL}
            )
        if exige_reglas_surtido and len(codigo_producto) < _MIN_LONGITUD_CODIGO_SURTIDO:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/CodigoComercial[%(b)s]/Codigo» "
                    "must be at least %(min)s characters on lines with «DetalleSurtido» (CABYS assortments)."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque, "min": _MIN_LONGITUD_CODIGO_SURTIDO}
            )


def aplicar_validacion_linea_detalle_campos_producto_v44(raiz: _Element) -> None:
    """Cantidad (>0 and format), UnidadMedida (system catalog), CodigoComercial (annex p. 27)."""
    tipo_doc, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    if not tipo_doc or tipo_doc == "REP" or not lineas:
        return

    for indice_linea, linea in enumerate(lineas, start=1):
        campos_linea = _hijos_directos_texto(linea)
        _validar_cantidad_linea(campos_linea.get("Cantidad", ""), tipo_doc, indice_linea)
        _validar_unidad_medida_linea(campos_linea.get("UnidadMedida", ""), tipo_doc, indice_linea)
        exige_surtido = _linea_declara_surtido(linea)
        _validar_codigos_comerciales_linea(linea, tipo_doc, indice_linea, exige_surtido)
