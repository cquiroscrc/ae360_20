# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — reglas complementarias de «MensajeHacienda» (pp. 63–64)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import ErrorValidacionReglasHacienda, _hijos_directos_texto
from .validacion_numero_identificacion_hacienda_cr import validar_numero_por_tipo_identificacion

if TYPE_CHECKING:
    from lxml.etree import _Element

_MENSAJES_VALIDOS = frozenset({"1", "3"})
_TIPOS_ID_VALIDOS = frozenset({"01", "02", "03", "04", "05", "06"})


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


def _validar_tipo_numero(
    prefijo: str,
    tipo: str,
    numero: str,
) -> None:
    if tipo not in _TIPOS_ID_VALIDOS:
        raise ErrorValidacionReglasHacienda(
            _("«%(pref)s» debe estar entre los códigos 01, 02, 03, 04, 05 y 06.") % {"pref": prefijo}
        )
    validar_numero_por_tipo_identificacion(
        (numero or "").strip(),
        tipo,
        "MH",
        prefijo_campo=prefijo,
    )


def aplicar_validacion_mensaje_hacienda_v44(raiz: _Element) -> None:
    """Valida reglas de negocio del MensajeHacienda que no cubre el XSD."""
    hijos = _hijos_directos_texto(raiz)

    mensaje = (hijos.get("Mensaje") or "").strip()
    if mensaje not in _MENSAJES_VALIDOS:
        raise ErrorValidacionReglasHacienda(_("«Mensaje» debe ser 1 (aceptado) o 3 (rechazado)."))

    estado = (hijos.get("EstadoMensaje") or "").strip()
    if not estado:
        raise ErrorValidacionReglasHacienda(_("«EstadoMensaje» es obligatorio."))
    if len(estado) > 9:
        raise ErrorValidacionReglasHacienda(_("«EstadoMensaje» permite como máximo 9 caracteres."))

    detalle = (hijos.get("DetalleMensaje") or "").strip()
    if not detalle:
        raise ErrorValidacionReglasHacienda(_("«DetalleMensaje» es obligatorio y no puede ir vacío."))

    nombre_emisor = (hijos.get("NombreEmisor") or "").strip()
    if not nombre_emisor:
        raise ErrorValidacionReglasHacienda(_("«NombreEmisor» es obligatorio."))
    if len(nombre_emisor) > 100:
        raise ErrorValidacionReglasHacienda(_("«NombreEmisor» permite como máximo 100 caracteres."))

    tipo_emisor = (hijos.get("TipoIdentificacionEmisor") or "").strip()
    numero_emisor = (hijos.get("NumeroCedulaEmisor") or "").strip()
    if not tipo_emisor or not numero_emisor:
        raise ErrorValidacionReglasHacienda(
            _("«TipoIdentificacionEmisor» y «NumeroCedulaEmisor» son obligatorios.")
        )
    _validar_tipo_numero("Emisor", tipo_emisor, numero_emisor)

    tipo_receptor = (hijos.get("TipoIdentificacionReceptor") or "").strip()
    numero_receptor = (hijos.get("NumeroCedulaReceptor") or "").strip()
    nombre_receptor = (hijos.get("NombreReceptor") or "").strip()
    if nombre_receptor and len(nombre_receptor) > 100:
        raise ErrorValidacionReglasHacienda(_("«NombreReceptor» permite como máximo 100 caracteres."))
    if bool(tipo_receptor) != bool(numero_receptor):
        raise ErrorValidacionReglasHacienda(
            _("«TipoIdentificacionReceptor» y «NumeroCedulaReceptor» deben enviarse juntos o no enviarse.")
        )
    if tipo_receptor and numero_receptor:
        _validar_tipo_numero("Receptor", tipo_receptor, numero_receptor)

    if (hijos.get("MontoTotalImpuesto") or "").strip():
        _parse_decimal_no_negativo(hijos.get("MontoTotalImpuesto", ""), "MontoTotalImpuesto")
    _parse_decimal_no_negativo(hijos.get("TotalFactura", ""), "TotalFactura")
