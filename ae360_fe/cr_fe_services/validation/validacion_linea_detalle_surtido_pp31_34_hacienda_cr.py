# -*- coding: utf-8 -*-
"""
Reglas Hacienda CR v4.4 — surtido pp. 31–34 (subtotal, IVA fábrica, base, «ImpuestoSurtido»).

Catálogos: Nota 8, Nota 8.1 (tarifa IVA), Nota 21 (IVA fábrica); ver ``catalogos_fe_hacienda_cr``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from .catalogos_fe_hacienda_cr import (
    CODIGOS_IVA_COBRADO_FABRICA_NOTA_21_FE_CR,
    CODIGOS_IMPUESTO_NOTA_8_FE_CR,
    CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR,
)
from .contexto_validacion_fe_v44 import tarifas_iva_xml_nota_8_1_permitidas_por_codigo
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_linea_detalle_campos_producto_hacienda_cr import _contar_digitos_enteros_y_decimales

if TYPE_CHECKING:
    from lxml.etree import _Element

_TIPOS_CON_BASE_IVA_FABRICA_SURTIDO: frozenset[str] = frozenset({"FE", "TE", "NC", "ND"})

_MAX_ENTEROS_DINERO_SURTIDO = 13
_MAX_DECIMALES_DINERO_SURTIDO = 5
_MAX_ENTEROS_CANTIDAD_UM_ESPECIFICO = 5
_MAX_DECIMALES_CANTIDAD_UM_ESPECIFICO = 2
_MAX_ENTEROS_TARIFA_SURTIDO = 2
_MAX_DECIMALES_TARIFA_SURTIDO = 2
_MAX_ENTEROS_PROPORCION_SURTIDO = 3
_MAX_DECIMALES_PROPORCION_SURTIDO = 5
_MIN_LONGITUD_CODIGO_IMPUESTO_OTRO_SURTIDO = 5
_MAX_LONGITUD_CODIGO_IMPUESTO_OTRO_SURTIDO = 100
_MAX_REPETICIONES_IMPUESTO_SURTIDO = 1000

_PREFIJO = "[{tipo_doc}] «LineaDetalle[{il}]/DetalleSurtido[{ib}]/LineaDetalleSurtido[{ils}]»"


def _msg(tipo_doc: str, il: int, ib: int, ils: int) -> str:
    return _PREFIJO.format(tipo_doc=tipo_doc, il=il, ib=ib, ils=ils)


def _parse_dec_obl(
    texto: str,
    etiqueta: str,
    tipo_doc: str,
    il: int,
    ib: int,
    ils: int,
    ref: str,
) -> Decimal:
    t = (texto or "").strip()
    pref = _msg(tipo_doc, il, ib, ils)
    if not t:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«%(tag)s» is required (%(ref)s).") % {"pref": pref, "tag": etiqueta, "ref": ref}
        )
    try:
        v = Decimal(t.replace(",", "."))
    except InvalidOperation as exc:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«%(tag)s» is not a valid decimal (%(ref)s).") % {"pref": pref, "tag": etiqueta, "ref": ref}
        ) from exc
    if not v.is_finite():
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«%(tag)s» must be a finite number (%(ref)s).") % {"pref": pref, "tag": etiqueta, "ref": ref}
        )
    return v


def _parse_dec_opt(texto: str) -> Decimal | None:
    t = (texto or "").strip()
    if not t:
        return None
    try:
        v = Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _rango_dec(
    valor: Decimal,
    etiqueta: str,
    max_e: int,
    max_d: int,
    tipo_doc: str,
    il: int,
    ib: int,
    ils: int,
    ref: str,
) -> None:
    e, d = _contar_digitos_enteros_y_decimales(valor)
    if e > max_e or d > max_d:
        pref = _msg(tipo_doc, il, ib, ils)
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«%(tag)s» allows at most %(me)s integer digits and %(md)s decimal places (%(ref)s)."
            )
            % {"pref": pref, "tag": etiqueta, "me": max_e, "md": max_d, "ref": ref}
        )


def _tiene_descuento_regalia_o_bonificacion(linea_surtido: _Element) -> bool:
    for nodo in _hijos_directos_por_nombre(linea_surtido, "DescuentoSurtido"):
        c = (_hijos_directos_texto(nodo).get("CodigoDescuentoSurtido") or "").strip()
        if c in ("01", "03"):
            return True
    return False


def _validar_datos_impuesto_especifico(
    nodo_imp: _Element,
    tipo_doc: str,
    il: int,
    ib: int,
    ils: int,
    ii: int,
    cod_imp: str,
    cantidad_componente: Decimal,
) -> None:
    pref = _msg(tipo_doc, il, ib, ils)
    nodos = _hijos_directos_por_nombre(nodo_imp, "DatosImpuestoEspecificoSurtido")
    if cod_imp not in ("04", "05", "06"):
        if nodos and any(len(list(n)) > 0 for n in nodos):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«ImpuestoSurtido[%(ii)s]/DatosImpuestoEspecificoSurtido» only applies with "
                    "tax codes 04, 05 or 06 (Note 8 / p. 33)."
                )
                % {"pref": pref, "ii": ii}
            )
        return
    if not nodos or not list(nodos[0]):
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/With «CodigoImpuestoSurtido» %(cod)s, «DatosImpuestoEspecificoSurtido» is mandatory "
                "(Note 8 / p. 33)."
            )
            % {"pref": pref, "cod": cod_imp}
        )
    datos = nodos[0]
    h = _hijos_directos_texto(datos)

    cant_um = _parse_dec_obl(
        h.get("CantidadUnidadMedidaSurtido", ""),
        "CantidadUnidadMedidaSurtido",
        tipo_doc,
        il,
        ib,
        ils,
        "p. 33",
    )
    _rango_dec(
        cant_um,
        "CantidadUnidadMedidaSurtido",
        _MAX_ENTEROS_CANTIDAD_UM_ESPECIFICO,
        _MAX_DECIMALES_CANTIDAD_UM_ESPECIFICO,
        tipo_doc,
        il,
        ib,
        ils,
        "p. 33",
    )

    proporcion: Decimal | None = None
    if cod_imp == "04":
        porc = _parse_dec_obl(
            h.get("PorcentajeSurtido", ""),
            "PorcentajeSurtido",
            tipo_doc,
            il,
            ib,
            ils,
            "p. 33",
        )
        _rango_dec(
            porc,
            "PorcentajeSurtido",
            _MAX_ENTEROS_TARIFA_SURTIDO,
            _MAX_DECIMALES_TARIFA_SURTIDO,
            tipo_doc,
            il,
            ib,
            ils,
            "p. 33",
        )
        proporcion = _parse_dec_obl(
            h.get("ProporcionSurtido", ""),
            "ProporcionSurtido",
            tipo_doc,
            il,
            ib,
            ils,
            "p. 33",
        )
        _rango_dec(
            proporcion,
            "ProporcionSurtido",
            _MAX_ENTEROS_PROPORCION_SURTIDO,
            _MAX_DECIMALES_PROPORCION_SURTIDO,
            tipo_doc,
            il,
            ib,
            ils,
            "p. 33",
        )
        q = Decimal("0.00001")
        esp = (cant_um * porc / Decimal("100")).quantize(q, rounding=ROUND_HALF_UP)
        rec = proporcion.quantize(q, rounding=ROUND_HALF_UP)
        if esp != rec:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«ProporcionSurtido» must equal «CantidadUnidadMedidaSurtido» × "
                    "«PorcentajeSurtido» / 100 (expected %(exp)s, received %(got)s; p. 33)."
                )
                % {"pref": pref, "exp": esp, "got": rec}
            )
    else:
        if (h.get("PorcentajeSurtido") or "").strip():
            raise ErrorValidacionReglasHacienda(
                _("%(pref)s/«PorcentajeSurtido» only applies with tax code 04 (p. 33).") % {"pref": pref}
            )
        if (h.get("ProporcionSurtido") or "").strip():
            raise ErrorValidacionReglasHacienda(
                _("%(pref)s/«ProporcionSurtido» only applies with tax code 04 (p. 33).") % {"pref": pref}
            )

    if cod_imp == "05":
        vol = _parse_dec_obl(
            h.get("VolumenUnidadConsumoSurtido", ""),
            "VolumenUnidadConsumoSurtido",
            tipo_doc,
            il,
            ib,
            ils,
            "p. 34",
        )
        _rango_dec(
            vol,
            "VolumenUnidadConsumoSurtido",
            _MAX_ENTEROS_CANTIDAD_UM_ESPECIFICO,
            _MAX_DECIMALES_CANTIDAD_UM_ESPECIFICO,
            tipo_doc,
            il,
            ib,
            ils,
            "p. 34",
        )
    elif (h.get("VolumenUnidadConsumoSurtido") or "").strip():
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/«VolumenUnidadConsumoSurtido» only applies with tax code 05 (p. 34).") % {"pref": pref}
        )

    imp_u = _parse_dec_obl(
        h.get("ImpuestoUnidadSurtido", ""),
        "ImpuestoUnidadSurtido",
        tipo_doc,
        il,
        ib,
        ils,
        "p. 34",
    )
    _rango_dec(
        imp_u,
        "ImpuestoUnidadSurtido",
        _MAX_ENTEROS_DINERO_SURTIDO,
        _MAX_DECIMALES_DINERO_SURTIDO,
        tipo_doc,
        il,
        ib,
        ils,
        "p. 34",
    )

    if cod_imp == "04" and proporcion is not None:
        monto_imp = _parse_dec_opt(_hijos_directos_texto(nodo_imp).get("MontoImpuestoSurtido", ""))
        if monto_imp is not None and monto_imp > 0:
            qm = Decimal("0.00001")
            esp_m = (cantidad_componente * proporcion * imp_u).quantize(qm, rounding=ROUND_HALF_UP)
            rec_m = monto_imp.quantize(qm, rounding=ROUND_HALF_UP)
            if esp_m != rec_m:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(pref)s/With tax 04, «MontoImpuestoSurtido» should equal "
                        "«CantidadSurtido» × «ProporcionSurtido» × «ImpuestoUnidadSurtido» "
                        "(expected %(exp)s, received %(got)s; p. 34)."
                    )
                    % {"pref": pref, "exp": esp_m, "got": rec_m}
                )


def _validar_un_impuesto_surtido(
    nodo_imp: _Element,
    tipo_doc: str,
    il: int,
    ib: int,
    ils: int,
    ii: int,
    monto_total: Decimal,
    cantidad_componente: Decimal,
    usar_monto_total_iva: bool,
    base_imponible: Decimal | None,
    validar_datos_especificos: bool,
) -> None:
    pref = _msg(tipo_doc, il, ib, ils)
    hi = _hijos_directos_texto(nodo_imp)
    cod = (hi.get("CodigoImpuestoSurtido") or "").strip()
    if len(cod) != 2 or not cod.isdigit() or cod not in CODIGOS_IMPUESTO_NOTA_8_FE_CR:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«ImpuestoSurtido[%(ii)s]/CodigoImpuestoSurtido» must be a valid Note 8 code "
                "(received: %(cod)r)."
            )
            % {"pref": pref, "ii": ii, "cod": cod}
        )

    otro = (hi.get("CodigoImpuestoOTROSurtido") or "").strip()
    if cod == "99":
        if len(otro) < _MIN_LONGITUD_CODIGO_IMPUESTO_OTRO_SURTIDO or len(otro) > _MAX_LONGITUD_CODIGO_IMPUESTO_OTRO_SURTIDO:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/With tax 99, «CodigoImpuestoOTROSurtido» is mandatory "
                    "(%(min)s–%(max)s characters; p. 32)."
                )
                % {
                    "pref": pref,
                    "min": _MIN_LONGITUD_CODIGO_IMPUESTO_OTRO_SURTIDO,
                    "max": _MAX_LONGITUD_CODIGO_IMPUESTO_OTRO_SURTIDO,
                }
            )
    elif otro:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«CodigoImpuestoOTROSurtido» only applies with tax code 99 (p. 32)."
            )
            % {"pref": pref}
        )

    tarifa_cod = (hi.get("CodigoTarifaIVASurtido") or "").strip()
    if cod in {"01", "07"}:
        if len(tarifa_cod) != 2 or tarifa_cod not in CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/With tax code %(cod)s, «CodigoTarifaIVASurtido» is mandatory and must comply with "
                    "Note 8.1 (received: %(tc)r)."
                )
                % {"pref": pref, "cod": cod, "tc": tarifa_cod}
            )
    elif tarifa_cod:
        if len(tarifa_cod) != 2 or tarifa_cod not in CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«CodigoTarifaIVASurtido» «%(tc)s» is not valid (Note 8.1)."
                )
                % {"pref": pref, "tc": tarifa_cod}
            )

    tarifa_pct = _parse_dec_opt(hi.get("TarifaSurtido", ""))
    if cod in ("01", "02", "07", "99"):
        if tarifa_pct is None:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«TarifaSurtido» is mandatory with «CodigoImpuestoSurtido» %(cod)s (p. 32–33)."
                )
                % {"pref": pref, "cod": cod}
            )
        _rango_dec(
            tarifa_pct,
            "TarifaSurtido",
            _MAX_ENTEROS_TARIFA_SURTIDO,
            _MAX_DECIMALES_TARIFA_SURTIDO,
            tipo_doc,
            il,
            ib,
            ils,
            "p. 32",
        )
        if cod in {"01", "07"}:
            permitidas = tarifas_iva_xml_nota_8_1_permitidas_por_codigo(tarifa_cod)
            centavos = Decimal("0.01")
            tarifa_cuantizada = tarifa_pct.quantize(centavos, rounding=ROUND_HALF_UP)
            if permitidas and tarifa_cuantizada not in permitidas:
                valores = ", ".join(str(v) for v in sorted(permitidas, key=float))
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(pref)s/«TarifaSurtido» (%(t)s) must be one of the allowed rates for "
                        "«CodigoTarifaIVASurtido» %(tc)s (allowed: %(permitidas)s; Note 8.1 / account.tax)."
                    )
                    % {"pref": pref, "t": tarifa_pct, "tc": tarifa_cod, "permitidas": valores}
                )

    monto_imp = _parse_dec_obl(
        hi.get("MontoImpuestoSurtido", ""),
        "MontoImpuestoSurtido",
        tipo_doc,
        il,
        ib,
        ils,
        "p. 34",
    )
    _rango_dec(
        monto_imp,
        "MontoImpuestoSurtido",
        _MAX_ENTEROS_DINERO_SURTIDO,
        _MAX_DECIMALES_DINERO_SURTIDO,
        tipo_doc,
        il,
        ib,
        ils,
        "p. 34",
    )

    if validar_datos_especificos and cod in ("04", "05", "06"):
        _validar_datos_impuesto_especifico(
            nodo_imp, tipo_doc, il, ib, ils, ii, cod, cantidad_componente
        )

    if cod == "01" and tarifa_pct is not None and tarifa_pct > 0 and tipo_doc != "FEE":
        base_para = monto_total if usar_monto_total_iva else base_imponible
        if base_para is None:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/To validate VAT (01) without discount 01/03 on surtido, «BaseImponibleSurtido» "
                    "is required (p. 34)."
                )
                % {"pref": pref}
            )
        q = Decimal("0.00001")
        esp = (base_para * tarifa_pct / Decimal("100")).quantize(q, rounding=ROUND_HALF_UP)
        rec = monto_imp.quantize(q, rounding=ROUND_HALF_UP)
        if esp != rec:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«MontoImpuestoSurtido» (VAT) should be base × rate / 100 "
                    "(base %(bp)s, rate %(tp)s %% ; expected %(exp)s, received %(got)s; p. 34)."
                )
                % {"pref": pref, "bp": base_para, "tp": tarifa_pct, "exp": esp, "got": rec}
            )


def validar_linea_detalle_surtido_pp_31_34(
    linea_surtido: _Element,
    tipo_doc: str,
    indice_linea: int,
    indice_bloque: int,
    indice_ls: int,
    monto_total: Decimal,
    saldo_tras_descuentos: Decimal,
    cantidad_componente: Decimal,
) -> None:
    il, ib, ils = indice_linea, indice_bloque, indice_ls
    pref = _msg(tipo_doc, il, ib, ils)
    h = _hijos_directos_texto(linea_surtido)
    q = Decimal("0.00001")

    sub = _parse_dec_obl(h.get("SubTotalSurtido", ""), "SubTotalSurtido", tipo_doc, il, ib, ils, "p. 31")
    _rango_dec(
        sub,
        "SubTotalSurtido",
        _MAX_ENTEROS_DINERO_SURTIDO,
        _MAX_DECIMALES_DINERO_SURTIDO,
        tipo_doc,
        il,
        ib,
        ils,
        "p. 31",
    )
    esp_sub = saldo_tras_descuentos.quantize(q, rounding=ROUND_HALF_UP)
    rec_sub = sub.quantize(q, rounding=ROUND_HALF_UP)
    if esp_sub != rec_sub:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«SubTotalSurtido» must match the balance after discounts "
                "(expected %(exp)s, received %(got)s; p. 31)."
            )
            % {"pref": pref, "exp": esp_sub, "got": rec_sub}
        )

    iva_fab = (h.get("IVACobradoFabricaSurtido") or "").strip()
    base_txt = (h.get("BaseImponibleSurtido") or "").strip()

    if tipo_doc == "FEE":
        if iva_fab:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«IVACobradoFabricaSurtido» does not apply to FEE (p. 31 / export XSD)."
                )
                % {"pref": pref}
            )
        if base_txt:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«BaseImponibleSurtido» does not apply to FEE (p. 31 / export XSD)."
                )
                % {"pref": pref}
            )
        base_imp: Decimal | None = None
    elif tipo_doc in _TIPOS_CON_BASE_IVA_FABRICA_SURTIDO:
        if iva_fab and iva_fab not in CODIGOS_IVA_COBRADO_FABRICA_NOTA_21_FE_CR:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/«IVACobradoFabricaSurtido» «%(v)s» is not valid (Note 21 / p. 31)."
                )
                % {"pref": pref, "v": iva_fab}
            )
        base_imp = _parse_dec_obl(base_txt, "BaseImponibleSurtido", tipo_doc, il, ib, ils, "p. 31")
        if base_imp <= 0:
            raise ErrorValidacionReglasHacienda(
                _("%(pref)s/«BaseImponibleSurtido» must be greater than zero (p. 31).") % {"pref": pref}
            )
        _rango_dec(
            base_imp,
            "BaseImponibleSurtido",
            _MAX_ENTEROS_DINERO_SURTIDO,
            _MAX_DECIMALES_DINERO_SURTIDO,
            tipo_doc,
            il,
            ib,
            ils,
            "p. 31",
        )
        if iva_fab == "01" and base_imp <= 0:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(pref)s/With «IVACobradoFabricaSurtido» 01, «BaseImponibleSurtido» must be > 0 (p. 31)."
                )
                % {"pref": pref}
            )
    else:
        base_imp = _parse_dec_opt(base_txt)

    nodos_imp = _hijos_directos_por_nombre(linea_surtido, "ImpuestoSurtido")
    if not nodos_imp:
        raise ErrorValidacionReglasHacienda(
            _("%(pref)s/At least one «ImpuestoSurtido» is required (pp. 32–34).") % {"pref": pref}
        )
    if len(nodos_imp) > _MAX_REPETICIONES_IMPUESTO_SURTIDO:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(pref)s/«ImpuestoSurtido» allows at most %(max)s repetitions (XSD)."
            )
            % {"pref": pref, "max": _MAX_REPETICIONES_IMPUESTO_SURTIDO}
        )

    usar_monto_total = _tiene_descuento_regalia_o_bonificacion(linea_surtido)
    datos_esp = tipo_doc in _TIPOS_CON_BASE_IVA_FABRICA_SURTIDO

    for ii, nodo in enumerate(nodos_imp, start=1):
        _validar_un_impuesto_surtido(
            nodo,
            tipo_doc,
            il,
            ib,
            ils,
            ii,
            monto_total,
            cantidad_componente,
            usar_monto_total,
            base_imp,
            datos_esp,
        )
