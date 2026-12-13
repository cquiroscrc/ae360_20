# -*- coding: utf-8 -*-
"""
Hacienda CR v4.4 — «Exoneracion» under «Impuesto», «ImpuestoAsumidoEmisorFabrica», «ImpuestoNeto»,
«MontoTotalLinea» (annex pp. 45–47).

Applies to document types whose «LineaDetalle» follows the domestic XSD shape (FE, FEC, TE, NC, ND).
Export (FEE) uses a different «ImpuestoType» (no «Exoneracion» here); only «MontoTotalLinea» vs «SubTotal»
and gross «Monto» is checked when «ImpuestoNeto» is absent. REP: no «Exoneracion» in XSD — net line only.
"""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from .catalogos_fe_hacienda_cr import (
    CODIGOS_NOMBRE_INSTITUCION_EXONERACION_NOTA_23_FE_CR,
    CODIGOS_TIPO_DOCUMENTO_EXONERACION_NOTA_10_1_FE_CR,
    CODIGOS_TIPO_EXO_REQUIEREN_ARTICULO_FE_CR,
    CODIGOS_TIPO_EXO_VERIFICAN_TARIFA_EXONERADA_FE_CR,
)
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz
from .validacion_linea_detalle_campos_producto_hacienda_cr import (
    _contar_digitos_enteros_y_decimales,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_TOLERANCIA_DINERO = Decimal("0.00002")
_MAX_ENTEROS_DINERO = 13
_MAX_DECIMALES_DINERO = 5
_MAX_ENTEROS_TARIFA_EXO = 4
_MAX_DECIMALES_TARIFA_EXO = 2
_MAX_DIGITOS_ARTICULO_INCISO = 6
_MIN_NUMERO_DOC_EXO = 3
_MAX_NUMERO_DOC_EXO = 40
_MIN_OTRO_TIPO_DOC_EXO = 5
_MAX_OTRO_TIPO_DOC_EXO = 100
_MIN_OTRO_INSTITUCION = 5
_MAX_OTRO_INSTITUCION = 160

_DOC_CON_EXONERACION_COMPLETA: frozenset[str] = frozenset({"FE", "FEC", "TE", "NC", "ND"})


def _line_path(doc: str, line_index: int) -> str:
    return f"[{doc}] «DetalleServicio/LineaDetalle[{line_index}]»"


def _impuesto_path(doc: str, line_index: int, imp_index: int) -> str:
    return f"[{doc}] «DetalleServicio/LineaDetalle[{line_index}]/Impuesto[{imp_index}]»"


def _parse_decimal(texto: str) -> Decimal | None:
    t = (texto or "").strip()
    if not t:
        return None
    try:
        v = Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _validar_escala_dinero(valor: Decimal, path: str, etiqueta: str, ref: str) -> None:
    e, d = _contar_digitos_enteros_y_decimales(valor)
    if e > _MAX_ENTEROS_DINERO or d > _MAX_DECIMALES_DINERO:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«%(tag)s» allows at most %(me)s integer digits and %(md)s decimal places (%(ref)s)."
            )
            % {"path": path, "tag": etiqueta, "me": _MAX_ENTEROS_DINERO, "md": _MAX_DECIMALES_DINERO, "ref": ref}
        )


def _validar_escala_tarifa_exonerada(valor: Decimal, path: str, ref: str) -> None:
    e, d = _contar_digitos_enteros_y_decimales(valor)
    if e > _MAX_ENTEROS_TARIFA_EXO or d > _MAX_DECIMALES_TARIFA_EXO:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«TarifaExonerada» allows at most 4 integer digits and 2 decimals (%(ref)s).")
            % {"path": path, "ref": ref}
        )


def _cerca(a: Decimal, b: Decimal) -> bool:
    q = Decimal("0.00001")
    return (a.quantize(q, rounding=ROUND_HALF_UP) - b.quantize(q, rounding=ROUND_HALF_UP)).copy_abs() <= _TOLERANCIA_DINERO


def _parse_fecha_hora_iso(texto: str) -> datetime | None:
    t = (texto or "").strip()
    if not t:
        return None
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(t)
    except ValueError:
        return None


def _base_para_exoneracion(linea: _Element) -> Decimal | None:
    """«SubTotal» o «BaseImponible» para cruce «MontoExoneracion» (anexo p. 46)."""
    h = _hijos_directos_texto(linea)
    base_txt = (h.get("BaseImponible") or "").strip()
    if base_txt:
        v = _parse_decimal(base_txt)
        if v is not None and v > 0:
            return v
    return _parse_decimal((h.get("SubTotal") or "").strip())


def _validar_bloque_exoneracion(
    exo: _Element,
    path_imp: str,
    hi: dict[str, str],
    monto_impuesto: Decimal,
    base_linea: Decimal | None,
) -> Decimal:
    """
    Valida hijos de «Exoneracion» y devuelve «MontoExoneracion» (0 si no numérico).
    """
    hx = _hijos_directos_texto(exo)
    if not any((hx.get(k) or "").strip() for k in hx):
        return Decimal("0")

    tipo = (hx.get("TipoDocumentoEX1") or "").strip()
    if len(tipo) != 2 or tipo not in CODIGOS_TIPO_DOCUMENTO_EXONERACION_NOTA_10_1_FE_CR:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Exoneracion/TipoDocumentoEX1» must be a valid two-digit code (Note 10.1 / annex p. 45).")
            % {"path": path_imp}
        )

    if tipo == "99":
        otro_tipo = (hx.get("TipoDocumentoOTRO") or "").strip()
        if len(otro_tipo) < _MIN_OTRO_TIPO_DOC_EXO or len(otro_tipo) > _MAX_OTRO_TIPO_DOC_EXO:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/With «TipoDocumentoEX1» 99, «TipoDocumentoOTRO» is mandatory (%(min)s–%(max)s chars; annex p. 44)."
                )
                % {"path": path_imp, "min": _MIN_OTRO_TIPO_DOC_EXO, "max": _MAX_OTRO_TIPO_DOC_EXO}
            )

    num_doc = (hx.get("NumeroDocumento") or "").strip()
    if len(num_doc) < _MIN_NUMERO_DOC_EXO or len(num_doc) > _MAX_NUMERO_DOC_EXO:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«Exoneracion/NumeroDocumento» is mandatory with %(min)s–%(max)s characters (annex p. 44)."
            )
            % {"path": path_imp, "min": _MIN_NUMERO_DOC_EXO, "max": _MAX_NUMERO_DOC_EXO}
        )

    if tipo in CODIGOS_TIPO_EXO_REQUIEREN_ARTICULO_FE_CR:
        art_txt = (hx.get("Articulo") or "").strip()
        if not art_txt:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Exoneracion/Articulo» is mandatory when «TipoDocumentoEX1» is %(tc)s (annex p. 45)."
                )
                % {"path": path_imp, "tc": tipo}
            )
        try:
            articulo = int(art_txt)
        except ValueError as exc:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«Exoneracion/Articulo» must be a valid integer (annex p. 45).") % {"path": path_imp}
            ) from exc
        if articulo < 0 or len(art_txt) > _MAX_DIGITOS_ARTICULO_INCISO:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«Exoneracion/Articulo» must fit in %(d)s digits (annex p. 45).")
                % {"path": path_imp, "d": _MAX_DIGITOS_ARTICULO_INCISO}
            )

    inciso_txt = (hx.get("Inciso") or "").strip()
    if inciso_txt:
        try:
            inciso = int(inciso_txt)
        except ValueError as exc:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«Exoneracion/Inciso» must be a valid integer when present (annex p. 45).")
                % {"path": path_imp}
            ) from exc
        if inciso < 0 or len(inciso_txt) > _MAX_DIGITOS_ARTICULO_INCISO:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«Exoneracion/Inciso» must fit in %(d)s digits (annex p. 45).")
                % {"path": path_imp, "d": _MAX_DIGITOS_ARTICULO_INCISO}
            )

    inst = (hx.get("NombreInstitucion") or "").strip()
    if len(inst) != 2 or inst not in CODIGOS_NOMBRE_INSTITUCION_EXONERACION_NOTA_23_FE_CR:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«Exoneracion/NombreInstitucion» must be a valid two-digit institution code (Note 23 / annex p. 45)."
            )
            % {"path": path_imp}
        )

    if inst == "99":
        otros = (hx.get("NombreInstitucionOtros") or "").strip()
        if len(otros) < _MIN_OTRO_INSTITUCION or len(otros) > _MAX_OTRO_INSTITUCION:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/With «NombreInstitucion» 99, «NombreInstitucionOtros» is mandatory "
                    "(%(min)s–%(max)s chars; annex p. 45)."
                )
                % {"path": path_imp, "min": _MIN_OTRO_INSTITUCION, "max": _MAX_OTRO_INSTITUCION}
            )

    fecha_txt = (hx.get("FechaEmisionEX") or "").strip()
    if not fecha_txt or _parse_fecha_hora_iso(fecha_txt) is None:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Exoneracion/FechaEmisionEX» is mandatory and must be a valid date-time (annex p. 45).")
            % {"path": path_imp}
        )

    tarifa_ex_txt = (hx.get("TarifaExonerada") or "").strip()
    tarifa_ex = _parse_decimal(tarifa_ex_txt)
    if tarifa_ex is None:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Exoneracion/TarifaExonerada» is mandatory and must be a valid decimal (annex p. 45–46).")
            % {"path": path_imp}
        )
    _validar_escala_tarifa_exonerada(tarifa_ex, path_imp, "annex p. 45–46")

    tarifa_imp_txt = (hi.get("Tarifa") or "").strip()
    tarifa_imp = _parse_decimal(tarifa_imp_txt) if tarifa_imp_txt else None
    if tipo in CODIGOS_TIPO_EXO_VERIFICAN_TARIFA_EXONERADA_FE_CR and tarifa_imp is not None:
        if tarifa_ex > tarifa_imp:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/For «TipoDocumentoEX1» %(tc)s, «TarifaExonerada» (%(te)s) must not exceed «Tarifa» (%(ti)s) "
                    "(annex p. 46)."
                )
                % {"path": path_imp, "tc": tipo, "te": tarifa_ex, "ti": tarifa_imp}
            )

    monto_ex_txt = (hx.get("MontoExoneracion") or "").strip()
    monto_ex = _parse_decimal(monto_ex_txt)
    if monto_ex is None:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Exoneracion/MontoExoneracion» is mandatory when «Exoneracion» is used (annex p. 46).")
            % {"path": path_imp}
        )
    if monto_ex < 0:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Exoneracion/MontoExoneracion» must be non-negative (annex p. 46).") % {"path": path_imp}
        )
    _validar_escala_dinero(monto_ex, path_imp, "MontoExoneracion", "annex p. 46 / XSD DecimalDineroType")

    if monto_ex > monto_impuesto:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«MontoExoneracion» (%(me)s) must not exceed «Monto» (%(mi)s) on the same «Impuesto» "
                "(annex p. 46; surtido with mixed rates allows «TarifaExonerada» 0 %% but not excess exoneration)."
            )
            % {"path": path_imp, "me": monto_ex, "mi": monto_impuesto}
        )

    if base_linea is not None and base_linea > 0 and tarifa_ex >= 0:
        esperado = (base_linea * tarifa_ex / Decimal("100")).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
        if not _cerca(monto_ex, esperado):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«MontoExoneracion» (%(me)s) should equal taxable base × «TarifaExonerada» / 100 "
                    "(base %(bp)s, rate %(te)s %% ; expected ≈ %(exp)s; annex p. 46)."
                )
                % {"path": path_imp, "me": monto_ex, "bp": base_linea, "te": tarifa_ex, "exp": esperado}
            )

    return monto_ex


def _validar_una_linea_pp45_47(linea: _Element, doc: str, line_index: int) -> None:
    path_linea = _line_path(doc, line_index)
    h_linea = _hijos_directos_texto(linea)
    subtotal = _parse_decimal((h_linea.get("SubTotal") or "").strip())
    impuesto_neto_txt = (h_linea.get("ImpuestoNeto") or "").strip()
    impuesto_neto = _parse_decimal(impuesto_neto_txt) if impuesto_neto_txt else None
    asumido_txt = (h_linea.get("ImpuestoAsumidoEmisorFabrica") or "").strip()
    asumido = _parse_decimal(asumido_txt) if asumido_txt else Decimal("0")
    if asumido_txt and asumido is not None:
        if asumido < 0:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«ImpuestoAsumidoEmisorFabrica» must be ≥ 0 (annex p. 46–47).") % {"path": path_linea}
            )
        _validar_escala_dinero(asumido, path_linea, "ImpuestoAsumidoEmisorFabrica", "annex p. 46 / XSD")

    base_exo = _base_para_exoneracion(linea)

    suma_montos = Decimal("0")
    suma_exoneraciones = Decimal("0")
    impuestos = _hijos_directos_por_nombre(linea, "Impuesto")

    for ii, nodo in enumerate(impuestos, start=1):
        path_imp = _impuesto_path(doc, line_index, ii)
        hi = _hijos_directos_texto(nodo)
        monto = _parse_decimal((hi.get("Monto") or "").strip())
        if monto is None:
            continue
        suma_montos += monto
        nodos_exo = _hijos_directos_por_nombre(nodo, "Exoneracion")
        if doc in _DOC_CON_EXONERACION_COMPLETA and nodos_exo and list(nodos_exo[0]):
            if len(nodos_exo) > 1:
                raise ErrorValidacionReglasHacienda(
                    _("%(path)s/«Exoneracion» allows at most one block per «Impuesto» (XSD).") % {"path": path_imp}
                )
            suma_exoneraciones += _validar_bloque_exoneracion(nodos_exo[0], path_imp, hi, monto, base_exo)

    esperado_neto = suma_montos - suma_exoneraciones - (asumido if asumido is not None else Decimal("0"))
    if doc == "FEE" and impuesto_neto is None:
        if subtotal is not None and esperado_neto is not None:
            mtl = _parse_decimal((h_linea.get("MontoTotalLinea") or "").strip())
            if mtl is not None:
                esp_mtl = (subtotal + esperado_neto).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
                if not _cerca(mtl, esp_mtl):
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«MontoTotalLinea» (%(mtl)s) should equal «SubTotal» + sum of «Impuesto/Monto» "
                            "− exonerations − «ImpuestoAsumidoEmisorFabrica» (expected ≈ %(exp)s; FEE / annex p. 47)."
                        )
                        % {"path": path_linea, "mtl": mtl, "exp": esp_mtl}
                    )
        return

    if impuesto_neto is not None:
        _validar_escala_dinero(impuesto_neto, path_linea, "ImpuestoNeto", "annex p. 47 / XSD")
        if not _cerca(impuesto_neto, esperado_neto):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«ImpuestoNeto» (%(in)s) should equal sum «Monto» − sum «MontoExoneracion» "
                    "− «ImpuestoAsumidoEmisorFabrica» (expected ≈ %(exp)s; annex p. 47)."
                )
                % {"path": path_linea, "in": impuesto_neto, "exp": esperado_neto}
            )

    mtl = _parse_decimal((h_linea.get("MontoTotalLinea") or "").strip())
    if mtl is None:
        return
    _validar_escala_dinero(mtl, path_linea, "MontoTotalLinea", "annex p. 47 / XSD")
    if subtotal is None or impuesto_neto is None:
        return
    esperado_mtl = (subtotal + impuesto_neto).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
    if not _cerca(mtl, esperado_mtl):
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«MontoTotalLinea» (%(mtl)s) should equal «SubTotal» + «ImpuestoNeto» "
                "(expected ≈ %(exp)s; annex p. 47)."
            )
            % {"path": path_linea, "mtl": mtl, "exp": esperado_mtl}
        )


def aplicar_validacion_linea_detalle_pp45_47_hacienda_v44(raiz: _Element) -> None:
    """Annex pp. 45–47 — «Exoneracion», «ImpuestoNeto», «MontoTotalLinea», «ImpuestoAsumidoEmisorFabrica»."""
    doc, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    if not doc or not lineas:
        return
    if doc not in _DOC_CON_EXONERACION_COMPLETA | frozenset({"FEE", "REP"}):
        return
    for line_index, linea in enumerate(lineas, start=1):
        _validar_una_linea_pp45_47(linea, doc, line_index)
