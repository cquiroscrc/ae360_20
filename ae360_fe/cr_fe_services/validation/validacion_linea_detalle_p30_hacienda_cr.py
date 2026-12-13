# -*- coding: utf-8 -*-
"""
Reglas Hacienda CR v4.4 — componente de surtido (anexo pp. 30–34: «LineaDetalleSurtido»).

- p. 30: «UnidadMedidaSurtido» (Nota 15), «TipoSurtido»/«CodigoSurtido» (Nota 12), cantidades y montos.
- pp. 31–34: subtotal, base/IVA fábrica e «ImpuestoSurtido» (Notas 8, 8.1, 21) en ``validacion_linea_detalle_surtido_pp31_34_hacienda_cr``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from .catalogos_fe_hacienda_cr import (
    CODIGOS_DESCUENTO_NOTA_20_FE_CR,
)
from .contexto_validacion_fe_v44 import (
    tipo_codigo_comercial_fe_codigo_valido,
    unidad_medida_fe_codigo_valido,
)
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_linea_detalle_surtido_pp31_34_hacienda_cr import validar_linea_detalle_surtido_pp_31_34
from .validacion_linea_detalle_campos_producto_hacienda_cr import (
    _contar_digitos_enteros_y_decimales,
    _MAX_LONGITUD_CODIGO_COMERCIAL,
    _MAX_REPETICIONES_CODIGO_COMERCIAL,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_TIPOS_CON_SURTIDO_NEGOCIO_P30: frozenset[str] = frozenset({"FE", "FEE", "TE", "NC", "ND"})

_MAX_LONGITUD_UNIDAD_MEDIDA_SURTIDO = 15
_MAX_LONGITUD_UNIDAD_MEDIDA_COMERCIAL_SURTIDO = 20
_MIN_LONGITUD_DETALLE_SURTIDO = 3
_MAX_LONGITUD_DETALLE_SURTIDO = 200
_MAX_ENTEROS_CANTIDAD_SURTIDO = 13
_MAX_DECIMALES_CANTIDAD_SURTIDO = 3
_MAX_ENTEROS_DINERO_SURTIDO = 13
_MAX_DECIMALES_DINERO_SURTIDO = 5
_MAX_REPETICIONES_DESCUENTO_SURTIDO = 5
_MIN_LONGITUD_DESCUENTO_SURTIDO_OTROS = 3
_MAX_LONGITUD_DESCUENTO_SURTIDO_OTROS = 80

_PREFIJO_BASE = (
    "[{tipo_doc}] «LineaDetalle[{indice_linea}]/DetalleSurtido[{indice_bloque}]/LineaDetalleSurtido[{indice_ls}]»"
)


def _prefijo_linea_surtido(
    tipo_doc: str, indice_linea: int, indice_bloque: int, indice_ls: int
) -> str:
    return _PREFIJO_BASE.format(
        tipo_doc=tipo_doc,
        indice_linea=indice_linea,
        indice_bloque=indice_bloque,
        indice_ls=indice_ls,
    )


def _parse_decimal_obligatorio(
    texto: str,
    etiqueta: str,
    tipo_doc: str,
    indice_linea: int,
    indice_bloque: int,
    indice_ls: int,
    ref_anexo: str = "p. 30",
) -> Decimal:
    t = (texto or "").strip()
    pref = _prefijo_linea_surtido(tipo_doc, indice_linea, indice_bloque, indice_ls)
    if not t:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«%(tag)s» is required (%(ref)s).")
            % {"pref": pref, "tag": etiqueta, "ref": ref_anexo}
        )
    try:
        valor = Decimal(t.replace(",", "."))
    except InvalidOperation as exc:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«%(tag)s» is not a valid decimal (%(ref)s).")
            % {"pref": pref, "tag": etiqueta, "ref": ref_anexo}
        ) from exc
    if not valor.is_finite():
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«%(tag)s» must be a finite number (%(ref)s).")
            % {"pref": pref, "tag": etiqueta, "ref": ref_anexo}
        )
    return valor


def _validar_rango_decimal(
    valor: Decimal,
    etiqueta: str,
    max_enteros: int,
    max_decimales: int,
    tipo_doc: str,
    indice_linea: int,
    indice_bloque: int,
    indice_ls: int,
    ref_anexo: str = "p. 30",
) -> None:
    enteros, decimales = _contar_digitos_enteros_y_decimales(valor)
    if enteros > max_enteros or decimales > max_decimales:
        pref = _prefijo_linea_surtido(tipo_doc, indice_linea, indice_bloque, indice_ls)
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«%(tag)s» allows at most %(me)s integer digits and %(md)s decimal places "
                "(%(ref)s / XSD)."
            )
            % {
                "pref": pref,
                "tag": etiqueta,
                "me": max_enteros,
                "md": max_decimales,
                "ref": ref_anexo,
            }
        )


def _validar_codigos_comerciales_surtido(
    linea_surtido: _Element,
    tipo_doc: str,
    indice_linea: int,
    indice_bloque: int,
    indice_ls: int,
) -> None:
    bloques = _hijos_directos_por_nombre(linea_surtido, "CodigoComercialSurtido")
    pref = _prefijo_linea_surtido(tipo_doc, indice_linea, indice_bloque, indice_ls)
    if len(bloques) > _MAX_REPETICIONES_CODIGO_COMERCIAL:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«CodigoComercialSurtido» allows at most %(max)s repetitions (p. 30).")
            % {"pref": pref, "max": _MAX_REPETICIONES_CODIGO_COMERCIAL}
        )
    for indice_bloque_cc, bloque in enumerate(bloques, start=1):
        campos = _hijos_directos_texto(bloque)
        tipo_s = (campos.get("TipoSurtido") or "").strip()
        codigo_s = (campos.get("CodigoSurtido") or "").strip()
        if not tipo_s:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«CodigoComercialSurtido[%(k)s]/TipoSurtido» is mandatory (Note 12 / p. 30)."
                )
                % {"pref": pref, "k": indice_bloque_cc}
            )
        if len(tipo_s) != 2 or not tipo_s.isdigit():
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«TipoSurtido» must be exactly 2 digits (Note 12; received: %(val)r)."
                )
                % {"pref": pref, "val": tipo_s}
            )
        if not tipo_codigo_comercial_fe_codigo_valido(tipo_s):
            raise ErrorValidacionReglasHacienda(
                _("%(pref)s/«TipoSurtido» «%(cod)s» is not a valid Note 12 code (p. 30).")
                % {"pref": pref, "cod": tipo_s}
            )
        if not codigo_s:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«CodigoComercialSurtido[%(k)s]/CodigoSurtido» is mandatory (p. 30)."
                )
                % {"pref": pref, "k": indice_bloque_cc}
            )
        if len(codigo_s) > _MAX_LONGITUD_CODIGO_COMERCIAL:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«CodigoSurtido» must not exceed %(max)s characters (p. 30)."
                )
                % {"pref": pref, "max": _MAX_LONGITUD_CODIGO_COMERCIAL}
            )


def _validar_descuentos_surtido(
    linea_surtido: _Element,
    tipo_doc: str,
    indice_linea: int,
    indice_bloque: int,
    indice_ls: int,
    monto_total: Decimal,
) -> Decimal:
    nodos = _hijos_directos_por_nombre(linea_surtido, "DescuentoSurtido")
    pref = _prefijo_linea_surtido(tipo_doc, indice_linea, indice_bloque, indice_ls)
    if len(nodos) > _MAX_REPETICIONES_DESCUENTO_SURTIDO:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«DescuentoSurtido» allows at most %(max)s repetitions (p. 30).")
            % {"pref": pref, "max": _MAX_REPETICIONES_DESCUENTO_SURTIDO}
        )
    base = monto_total
    for indice_d, nodo in enumerate(nodos, start=1):
        campos_d = _hijos_directos_texto(nodo)
        monto_desc = _parse_decimal_obligatorio(
            campos_d.get("MontoDescuentoSurtido", ""),
            "MontoDescuentoSurtido",
            tipo_doc,
            indice_linea,
            indice_bloque,
            indice_ls,
        )
        if monto_desc < 0:
            raise ErrorValidacionReglasHacienda(
                _("%(pref)s/«DescuentoSurtido[%(d)s]/MontoDescuentoSurtido» must not be negative (p. 30).")
                % {"pref": pref, "d": indice_d}
            )
        _validar_rango_decimal(
            monto_desc,
            "MontoDescuentoSurtido",
            _MAX_ENTEROS_DINERO_SURTIDO,
            _MAX_DECIMALES_DINERO_SURTIDO,
            tipo_doc,
            indice_linea,
            indice_bloque,
            indice_ls,
        )
        if monto_desc > base:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«DescuentoSurtido[%(d)s]/MontoDescuentoSurtido» must not exceed the "
                    "running balance after previous discounts (%(bal)s; p. 30 / discount chain)."
                )
                % {"pref": pref, "d": indice_d, "bal": base}
            )
        codigo_desc = (campos_d.get("CodigoDescuentoSurtido") or "").strip()
        if len(codigo_desc) != 2 or not codigo_desc.isdigit():
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«DescuentoSurtido[%(d)s]/CodigoDescuentoSurtido» must be a 2-digit code "
                    "(Note 20 / p. 30)."
                )
                % {"pref": pref, "d": indice_d}
            )
        if codigo_desc not in CODIGOS_DESCUENTO_NOTA_20_FE_CR:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«CodigoDescuentoSurtido» «%(cod)s» is not valid (Note 20 / p. 30)."
                )
                % {"pref": pref, "cod": codigo_desc}
            )
        otros = (campos_d.get("DescuentoSurtidoOtros") or "").strip()
        if codigo_desc == "99":
            if len(otros) < _MIN_LONGITUD_DESCUENTO_SURTIDO_OTROS or len(otros) > _MAX_LONGITUD_DESCUENTO_SURTIDO_OTROS:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(pref)s/With «CodigoDescuentoSurtido» 99, «DescuentoSurtidoOtros» is mandatory with "
                        "%(min)s–%(max)s characters (Note 20 / XSD)."
                    )
                    % {
                        "pref": pref,
                        "min": _MIN_LONGITUD_DESCUENTO_SURTIDO_OTROS,
                        "max": _MAX_LONGITUD_DESCUENTO_SURTIDO_OTROS,
                    }
                )
        elif otros:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«DescuentoSurtidoOtros» only applies when «CodigoDescuentoSurtido» is 99 (p. 30)."
                )
                % {"pref": pref}
            )
        base -= monto_desc
    return base


def validar_linea_detalle_surtido_tabla_p30(
    linea_surtido: _Element,
    tipo_doc: str,
    indice_linea: int,
    indice_bloque: int,
    indice_ls: int,
) -> None:
    """
    Reglas de negocio del anexo p. 30 sobre hijos de «LineaDetalleSurtido» (salvo «CodigoCABYSSurtido»,
    validado en p. 29 con catálogo local).

    Incluye pp. 31–34 vía ``validar_linea_detalle_surtido_pp_31_34``.

    Solo aplica a FE, FEE, TE, NC y ND (FEC/REP no usan surtido en la tabla).
    """
    if tipo_doc not in _TIPOS_CON_SURTIDO_NEGOCIO_P30:
        return

    _validar_codigos_comerciales_surtido(linea_surtido, tipo_doc, indice_linea, indice_bloque, indice_ls)

    campos = _hijos_directos_texto(linea_surtido)
    pref = _prefijo_linea_surtido(tipo_doc, indice_linea, indice_bloque, indice_ls)
    cantidad = _parse_decimal_obligatorio(
        campos.get("CantidadSurtido", ""),
        "CantidadSurtido",
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
    )
    if cantidad <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«CantidadSurtido» must be greater than zero (p. 30).") % {"pref": pref}
        )
    _validar_rango_decimal(
        cantidad,
        "CantidadSurtido",
        _MAX_ENTEROS_CANTIDAD_SURTIDO,
        _MAX_DECIMALES_CANTIDAD_SURTIDO,
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
    )

    unidad = (campos.get("UnidadMedidaSurtido") or "").strip()
    if not unidad:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«UnidadMedidaSurtido» is mandatory (Note 15 / p. 30).") % {"pref": pref}
        )
    if len(unidad) > _MAX_LONGITUD_UNIDAD_MEDIDA_SURTIDO:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«UnidadMedidaSurtido» allows at most %(max)s characters (XSD / p. 30)."
            )
            % {"pref": pref, "max": _MAX_LONGITUD_UNIDAD_MEDIDA_SURTIDO}
        )
    if not unidad_medida_fe_codigo_valido(unidad):
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«UnidadMedidaSurtido» «%(u)s» is not in the system unit catalogue (Note 15 / p. 30)."
            )
            % {"pref": pref, "u": unidad}
        )

    unidad_com = (campos.get("UnidadMedidaComercialSurtido") or "").strip()
    if unidad_com and len(unidad_com) > _MAX_LONGITUD_UNIDAD_MEDIDA_COMERCIAL_SURTIDO:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«UnidadMedidaComercialSurtido» allows at most %(max)s characters (p. 30)."
            )
            % {"pref": pref, "max": _MAX_LONGITUD_UNIDAD_MEDIDA_COMERCIAL_SURTIDO}
        )

    detalle = (campos.get("DetalleSurtido") or "").strip()
    if not detalle:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«DetalleSurtido» (component text) is mandatory (p. 30).") % {"pref": pref}
        )
    longitud_detalle = len(detalle)
    if longitud_detalle < _MIN_LONGITUD_DETALLE_SURTIDO or longitud_detalle > _MAX_LONGITUD_DETALLE_SURTIDO:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«DetalleSurtido» must be between %(min)s and %(max)s characters "
                "(p. 30; received: %(n)s)."
            )
            % {
                "pref": pref,
                "min": _MIN_LONGITUD_DETALLE_SURTIDO,
                "max": _MAX_LONGITUD_DETALLE_SURTIDO,
                "n": longitud_detalle,
            }
        )

    precio = _parse_decimal_obligatorio(
        campos.get("PrecioUnitarioSurtido", ""),
        "PrecioUnitarioSurtido",
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
    )
    if precio <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«PrecioUnitarioSurtido» must be greater than zero (p. 30).") % {"pref": pref}
        )
    _validar_rango_decimal(
        precio,
        "PrecioUnitarioSurtido",
        _MAX_ENTEROS_DINERO_SURTIDO,
        _MAX_DECIMALES_DINERO_SURTIDO,
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
    )

    monto_total = _parse_decimal_obligatorio(
        campos.get("MontoTotalSurtido", ""),
        "MontoTotalSurtido",
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
    )
    if monto_total <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«MontoTotalSurtido» must be greater than zero (p. 30).") % {"pref": pref}
        )
    _validar_rango_decimal(
        monto_total,
        "MontoTotalSurtido",
        _MAX_ENTEROS_DINERO_SURTIDO,
        _MAX_DECIMALES_DINERO_SURTIDO,
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
    )

    quantum = Decimal("0.00001")
    esperado = (cantidad * precio).quantize(quantum, rounding=ROUND_HALF_UP)
    recibido = monto_total.quantize(quantum, rounding=ROUND_HALF_UP)
    if esperado != recibido:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«MontoTotalSurtido» must match «CantidadSurtido» × «PrecioUnitarioSurtido» "
                "(expected %(exp)s, received %(got)s; p. 30)."
            )
            % {"pref": pref, "exp": esperado, "got": recibido}
        )

    saldo_tras_descuentos = _validar_descuentos_surtido(
        linea_surtido, tipo_doc, indice_linea, indice_bloque, indice_ls, monto_total
    )
    validar_linea_detalle_surtido_pp_31_34(
        linea_surtido,
        tipo_doc,
        indice_linea,
        indice_bloque,
        indice_ls,
        monto_total,
        saldo_tras_descuentos,
        cantidad,
    )
