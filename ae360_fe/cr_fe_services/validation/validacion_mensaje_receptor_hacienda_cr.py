# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — reglas complementarias de «MensajeReceptor» (pp. 61–62)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import ErrorValidacionReglasHacienda, _hijos_directos_texto

if TYPE_CHECKING:
    from lxml.etree import _Element

_MENSAJES_VALIDOS = frozenset({"1", "2", "3"})
_CONDICIONES_IVA_VALIDAS = frozenset({"01", "02", "03", "04", "05"})
_MAX_ANTIGUEDAD = timedelta(days=3650)


def _parse_fecha(texto: str, etiqueta: str) -> datetime:
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ErrorValidacionReglasHacienda(
            _("«%(tag)s» no tiene un formato xs:dateTime válido: %(val)r.")
            % {"tag": etiqueta, "val": texto}
        ) from exc


def _parse_decimal_no_negativo(texto: str, etiqueta: str) -> Decimal:
    try:
        valor = Decimal((texto or "").strip().replace(",", "."))
    except (InvalidOperation, AttributeError) as exc:
        raise ErrorValidacionReglasHacienda(
            _("«%(tag)s» debe ser un decimal válido.") % {"tag": etiqueta}
        ) from exc
    if not valor.is_finite() or valor < 0:
        raise ErrorValidacionReglasHacienda(
            _("«%(tag)s» debe ser un decimal mayor o igual a cero.") % {"tag": etiqueta}
        )
    return valor


def aplicar_validacion_mensaje_receptor_v44(raiz: _Element) -> None:
    """Valida reglas de negocio del MensajeReceptor que no cubre el XSD."""
    hijos = _hijos_directos_texto(raiz)

    fecha = (hijos.get("FechaEmisionDoc") or "").strip()
    if not fecha:
        raise ErrorValidacionReglasHacienda(_("«FechaEmisionDoc» es obligatorio."))
    fecha_doc = _parse_fecha(fecha, "FechaEmisionDoc")
    ahora = datetime.now(tz=timezone.utc)
    fecha_cmp = fecha_doc if fecha_doc.tzinfo else fecha_doc.replace(tzinfo=timezone.utc)
    if ahora - fecha_cmp > _MAX_ANTIGUEDAD:
        raise ErrorValidacionReglasHacienda(
            _("«FechaEmisionDoc» no puede tener una antigüedad mayor a 10 años.")
        )

    mensaje = (hijos.get("Mensaje") or "").strip()
    if mensaje not in _MENSAJES_VALIDOS:
        raise ErrorValidacionReglasHacienda(
            _("«Mensaje» debe ser 1, 2 o 3 (aceptado, aceptado parcial o rechazado).")
        )

    detalle = (hijos.get("DetalleMensaje") or "").strip()
    if mensaje in {"2", "3"} and len(detalle) < 5:
        raise ErrorValidacionReglasHacienda(
            _("«DetalleMensaje» es obligatorio y debe tener al menos 5 caracteres cuando «Mensaje» es 2 o 3.")
        )
    if detalle and (len(detalle) < 5 or len(detalle) > 160):
        raise ErrorValidacionReglasHacienda(
            _("«DetalleMensaje» debe tener entre 5 y 160 caracteres cuando se envía.")
        )

    condicion_iva = (hijos.get("CondicionImpuesto") or "").strip()
    if condicion_iva and condicion_iva not in _CONDICIONES_IVA_VALIDAS:
        raise ErrorValidacionReglasHacienda(
            _("«CondicionImpuesto» debe pertenecer a los códigos 01 a 05.")
        )

    if (hijos.get("MontoTotalImpuesto") or "").strip():
        _parse_decimal_no_negativo(hijos.get("MontoTotalImpuesto", ""), "MontoTotalImpuesto")
    _parse_decimal_no_negativo(hijos.get("TotalFactura", ""), "TotalFactura")

    for etiqueta in ("MontoTotalImpuestoAcreditar", "MontoTotalDeGastoAplicable"):
        valor = (hijos.get(etiqueta) or "").strip()
        if valor:
            _parse_decimal_no_negativo(valor, etiqueta)
