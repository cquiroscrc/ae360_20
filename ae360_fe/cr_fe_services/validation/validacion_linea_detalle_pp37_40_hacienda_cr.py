# -*- coding: utf-8 -*-
"""
Hacienda CR v4.4 — «LineaDetalle» tax block (annex pp. 37–42).

Covers main-line «BaseImponible», «Impuesto» (1–1000), «Codigo», «CodigoImpuestoOTRO»,
«CodigoTarifaIVA», «Tarifa», «FactorCalculoIVA», «DatosImpuestoEspecifico» and its children
per the tabulated annex and XSD «ImpuestoType» (FacturaElectronica v4.4).

Includes annex p. 41 (surtido: no «DatosImpuestoEspecifico» on parent «Impuesto» for codes 03–06),
p. 42 (parent «Monto» must match aggregated «MontoImpuestoSurtido» on «DetalleSurtido», same «Cantidad»
rule as «SubTotal» p. 36), and p. 42 formulas on non-surtido lines (IVA, used goods, cement, REP).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING

from odoo import _

from .catalogos_fe_hacienda_cr import (
    CODIGOS_IMPUESTO_NOTA_8_FE_CR,
    CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR,
)
from .contexto_validacion_fe_v44 import tarifas_iva_xml_nota_8_1_permitidas_por_codigo
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz
from .validacion_linea_detalle_campos_producto_hacienda_cr import (
    _contar_digitos_enteros_y_decimales,
    _linea_declara_surtido,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

# Annex p. 37 — «BaseImponible»: 1=mandatory, 4=not applicable.
_COND_BASE_IMPONIBLE_LINEA: dict[str, int] = {
    "FE": 1,
    "FEE": 4,
    "FEC": 1,
    "TE": 1,
    "NC": 1,
    "ND": 1,
    "REP": 4,
}

_TIPOS_CON_IMPUESTO_MINIMO_UNO: frozenset[str] = frozenset({"FE", "FEE", "FEC", "TE", "NC", "ND"})
_MAX_REPETICIONES_IMPUESTO_LINEA = 1000

_MIN_CODIGO_IMPUESTO_OTRO = 5
_MAX_CODIGO_IMPUESTO_OTRO = 100

_TARIFA_CEMENTO_PORCIENTO = Decimal("5")

_MAX_ENTEROS_TARIFA = 4
_MAX_DECIMALES_TARIFA = 2
_MAX_ENTEROS_FACTOR_IVA = 5
_MAX_DECIMALES_FACTOR_IVA = 4
_MAX_ENTEROS_CANT_UM = 7
_MAX_DECIMALES_CANT_UM = 2
_MAX_ENTEROS_PORCENTAJE = 4
_MAX_DECIMALES_PORCENTAJE = 2
_MAX_ENTEROS_PROPORCION = 10
_MAX_DECIMALES_PROPORCION = 5
_MAX_ENTEROS_VOLUMEN = 7
_MAX_DECIMALES_VOLUMEN = 2
_MAX_ENTEROS_IMPUESTO_UNIDAD = 13
_MAX_DECIMALES_IMPUESTO_UNIDAD = 5
_MAX_ENTEROS_MONTO_IMPUESTO = 13
_MAX_DECIMALES_MONTO_IMPUESTO = 5

_TOLERANCIA_PROPORCION = Decimal("0.00002")
_TOLERANCIA_MONTO_IMPUESTO = Decimal("0.00002")

_DESCUENTOS_REGALIA_BONIFICACION: frozenset[str] = frozenset({"01", "03"})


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


def _exigir_decimal_positivo(
    valor: Decimal | None,
    path: str,
    etiqueta: str,
    ref: str,
) -> Decimal:
    if valor is None:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«%(tag)s» is mandatory and must be a valid positive decimal (%(ref)s).")
            % {"path": path, "tag": etiqueta, "ref": ref}
        )
    if valor <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«%(tag)s» must be greater than zero (%(ref)s).") % {"path": path, "tag": etiqueta, "ref": ref}
        )
    return valor


def _validar_escala_decimal(
    valor: Decimal,
    path: str,
    etiqueta: str,
    max_enteros: int,
    max_decimales: int,
    ref: str,
) -> None:
    e, d = _contar_digitos_enteros_y_decimales(valor)
    if e > max_enteros or d > max_decimales:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«%(tag)s» allows at most %(me)s integer digits and %(md)s decimal places (%(ref)s)."
            )
            % {"path": path, "tag": etiqueta, "me": max_enteros, "md": max_decimales, "ref": ref}
        )


def _linea_tiene_descuento_codigo(linea: _Element, codigos: frozenset[str]) -> bool:
    for bloque in _hijos_directos_por_nombre(linea, "Descuento"):
        codigo = (_hijos_directos_texto(bloque).get("CodigoDescuento") or "").strip()
        if codigo in codigos:
            return True
    return False


def _monto_impuesto_cerca_esperado(recibido: Decimal, esperado: Decimal) -> bool:
    q = Decimal("0.00001")
    r = recibido.quantize(q, rounding=ROUND_HALF_UP)
    e = esperado.quantize(q, rounding=ROUND_HALF_UP)
    return (e - r).copy_abs() <= _TOLERANCIA_MONTO_IMPUESTO



def _clave_agregacion_impuesto(codigo_impuesto: str, codigo_otro: str) -> tuple[str, str]:
    """Clave para agrupar «Monto» padre con «MontoImpuestoSurtido» (Nota 8)."""
    cod = (codigo_impuesto or "").strip()
    otro = (codigo_otro or "").strip()
    if cod == "99":
        return cod, otro
    return cod, ""


def _iter_lineas_detalle_surtido(linea: _Element):
    for bloque in _hijos_directos_por_nombre(linea, "DetalleSurtido"):
        for linea_surtido in _hijos_directos_por_nombre(bloque, "LineaDetalleSurtido"):
            yield linea_surtido


def _contar_lineas_detalle_surtido(linea: _Element) -> int:
    return sum(1 for _ in _iter_lineas_detalle_surtido(linea))


def _sumar_montos_impuesto_surtido_por_clave(linea: _Element) -> dict[tuple[str, str], Decimal]:
    totales: dict[tuple[str, str], Decimal] = {}
    for linea_surtido in _iter_lineas_detalle_surtido(linea):
        for nodo_imp in _hijos_directos_por_nombre(linea_surtido, "ImpuestoSurtido"):
            hi = _hijos_directos_texto(nodo_imp)
            cod = (hi.get("CodigoImpuestoSurtido") or "").strip()
            otro = (hi.get("CodigoImpuestoOTROSurtido") or "").strip()
            clave = _clave_agregacion_impuesto(cod, otro)
            m = _parse_decimal((hi.get("MontoImpuestoSurtido") or "").strip())
            if m is None:
                m = Decimal("0")
            totales[clave] = totales.get(clave, Decimal("0")) + m
    return totales


def _sumar_montos_impuesto_padre_por_clave(impuestos: list) -> dict[tuple[str, str], Decimal]:
    totales: dict[tuple[str, str], Decimal] = {}
    for nodo in impuestos:
        h = _hijos_directos_texto(nodo)
        cod = (h.get("Codigo") or "").strip()
        otro = (h.get("CodigoImpuestoOTRO") or "").strip()
        clave = _clave_agregacion_impuesto(cod, otro)
        m = _parse_decimal((h.get("Monto") or "").strip())
        if m is None:
            m = Decimal("0")
        totales[clave] = totales.get(clave, Decimal("0")) + m
    return totales


def _monto_padre_esperado_desde_surtido(
    suma_componentes: Decimal,
    cantidad_principal: Decimal,
    num_lineas_surtido: int,
) -> Decimal:
    """Misma lógica que «SubTotal» p. 36: si hay más de una «LineaDetalleSurtido», × «Cantidad»."""
    q = Decimal("0.00001")
    if num_lineas_surtido > 1:
        return (suma_componentes * cantidad_principal).quantize(q, rounding=ROUND_HALF_UP)
    return suma_componentes.quantize(q, rounding=ROUND_HALF_UP)


def _validar_agregacion_monto_impuesto_padre_con_surtido(
    linea: _Element,
    doc: str,
    line_index: int,
    impuestos: list,
) -> None:
    """
    Anexo p. 42: «Monto» en «Impuesto» padre = suma de «MontoImpuestoSurtido» en componentes
    (misma regla de cantidad que «SubTotal» / «SubTotalSurtido», p. 36).
    """
    path_linea = _line_path(doc, line_index)
    cant_txt = (_hijos_directos_texto(linea).get("Cantidad") or "").strip()
    cantidad = _parse_decimal(cant_txt)
    if cantidad is None or cantidad <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Cantidad» is required and must be positive to validate surtido tax totals (annex p. 42).")
            % {"path": path_linea}
        )
    num_ls = _contar_lineas_detalle_surtido(linea)
    if num_ls < 1:
        return
    hijos = _sumar_montos_impuesto_surtido_por_clave(linea)
    padres = _sumar_montos_impuesto_padre_por_clave(impuestos)
    claves = set(hijos) | set(padres)
    for clave in claves:
        cod, otro = clave
        extra = (" («CodigoImpuestoOTRO» %(ot)s)" % {"ot": otro}) if otro else ""
        esperado = _monto_padre_esperado_desde_surtido(hijos.get(clave, Decimal("0")), cantidad, num_ls)
        recibido = padres.get(clave, Decimal("0"))
        if not _monto_impuesto_cerca_esperado(recibido, esperado):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/Aggregated «Impuesto»/«Monto» for tax code %(cod)s%(extra)s does not match "
                    "«MontoImpuestoSurtido» on «DetalleSurtido» lines (expected ≈ %(exp)s with %(n)s "
                    "«LineaDetalleSurtido» row(s), annex p. 42); received %(got)s."
                )
                % {
                    "path": path_linea,
                    "cod": cod,
                    "extra": extra,
                    "exp": esperado,
                    "n": num_ls,
                    "got": recibido,
                }
            )

def _validar_coherencia_monto_impuesto_anexo_p42(
    linea: _Element,
    doc: str,
    path_imp: str,
    cod: str,
    monto: Decimal,
    hijos_impuesto: dict[str, str],
) -> None:
    """Cruce «Monto» con tarifa/base/subtotal según anexo p. 42 (sin surtido en línea principal)."""
    hijos_linea = _hijos_directos_texto(linea)
    tarifa_codigo = (hijos_impuesto.get("CodigoTarifaIVA") or "").strip()
    if cod == "01" and tarifa_codigo == "10":
        if not _monto_impuesto_cerca_esperado(monto, Decimal("0")):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/With «CodigoTarifaIVA» 10 (exempt), «Monto» must be 0 (annex p. 42)."
                )
                % {"path": path_imp}
            )

    texto_tarifa = (hijos_impuesto.get("Tarifa") or "").strip()
    tarifa = _parse_decimal(texto_tarifa) if texto_tarifa else None

    if cod in {"01", "02", "07"} and tarifa is not None and tarifa > 0:
        if doc == "REP":
            base_para = _parse_decimal((hijos_linea.get("SubTotal") or "").strip())
        elif cod == "01" and _linea_tiene_descuento_codigo(linea, _DESCUENTOS_REGALIA_BONIFICACION):
            base_para = _parse_decimal((hijos_linea.get("MontoTotal") or "").strip())
        else:
            base_para = _parse_decimal((hijos_linea.get("BaseImponible") or "").strip())
        if base_para is not None and base_para > 0:
            esperado = base_para * tarifa / Decimal("100")
            if not _monto_impuesto_cerca_esperado(monto, esperado):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«Monto» (%(m)s) should equal taxable base × «Tarifa» / 100 "
                        "(expected ≈ %(exp)s for base %(bp)s and rate %(tp)s %% ; annex p. 42)."
                    )
                    % {"path": path_imp, "m": monto, "exp": esperado, "bp": base_para, "tp": tarifa}
                )

    if cod == "08":
        texto_factor = (hijos_impuesto.get("FactorCalculoIVA") or "").strip()
        factor = _parse_decimal(texto_factor) if texto_factor else None
        subtotal = _parse_decimal((hijos_linea.get("SubTotal") or "").strip())
        if factor is not None and subtotal is not None and subtotal > 0:
            esperado = factor * subtotal
            if not _monto_impuesto_cerca_esperado(monto, esperado):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«Monto» (%(m)s) should equal «FactorCalculoIVA» × «SubTotal» "
                        "(expected ≈ %(exp)s; annex p. 42 / used goods)."
                    )
                    % {"path": path_imp, "m": monto, "exp": esperado}
                )

    if cod == "12" and tarifa is not None:
        subtotal = _parse_decimal((hijos_linea.get("SubTotal") or "").strip())
        if subtotal is not None and subtotal > 0:
            esperado = subtotal * tarifa / Decimal("100")
            if not _monto_impuesto_cerca_esperado(monto, esperado):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/For cement (code 12), «Monto» (%(m)s) should equal «SubTotal» × «Tarifa» / 100 "
                        "(expected ≈ %(exp)s; annex p. 42 / p. 44)."
                    )
                    % {"path": path_imp, "m": monto, "exp": esperado}
                )


def _obtener_condicion_venta_raiz(raiz: _Element) -> str:
    return (_hijos_directos_texto(raiz).get("CondicionVenta") or "").strip()


def _validar_base_imponible_linea(
    linea: _Element,
    doc: str,
    line_index: int,
) -> None:
    cond = _COND_BASE_IMPONIBLE_LINEA[doc]
    hijos = _hijos_directos_texto(linea)
    base_txt = (hijos.get("BaseImponible") or "").strip()
    iva_fab = (hijos.get("IVACobradoFabrica") or "").strip()

    if cond == 4 and base_txt:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«BaseImponible» does not apply to this document type (annex p. 37); it must not be sent.")
            % {"path": _line_path(doc, line_index)}
        )

    if iva_fab == "01" and doc in {"FE", "FEC", "TE", "NC", "ND"}:
        base = _parse_decimal(base_txt)
        base = _exigir_decimal_positivo(
            base,
            _line_path(doc, line_index),
            "BaseImponible",
            "annex p. 37 / factory VAT code 01",
        )
        _validar_escala_decimal(
            base,
            _line_path(doc, line_index),
            "BaseImponible",
            13,
            5,
            "annex p. 37 / XSD DecimalDineroType",
        )


def _impuesto_requiere_tarifa(cod: str) -> bool:
    return cod in {"01", "02", "07", "99", "12"}


def _validar_un_impuesto(
    nodo: _Element,
    linea: _Element,
    doc: str,
    line_index: int,
    imp_index: int,
    declara_surtido: bool,
) -> None:
    path_imp = _impuesto_path(doc, line_index, imp_index)
    h = _hijos_directos_texto(nodo)
    cod = (h.get("Codigo") or "").strip()

    if len(cod) != 2 or cod not in CODIGOS_IMPUESTO_NOTA_8_FE_CR:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Codigo» must be a valid two-digit tax code (Note 8; received: %(val)r).")
            % {"path": path_imp, "val": cod}
        )

    otro = (h.get("CodigoImpuestoOTRO") or "").strip()
    if cod == "99":
        if len(otro) < _MIN_CODIGO_IMPUESTO_OTRO or len(otro) > _MAX_CODIGO_IMPUESTO_OTRO:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/With tax code 99, «CodigoImpuestoOTRO» is mandatory with %(min)s–%(max)s characters "
                    "(annex p. 38 / XSD)."
                )
                % {"path": path_imp, "min": _MIN_CODIGO_IMPUESTO_OTRO, "max": _MAX_CODIGO_IMPUESTO_OTRO}
            )
    elif otro:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«CodigoImpuestoOTRO» only applies when «Codigo» is 99 (annex p. 38).") % {"path": path_imp}
        )

    tarifa_cod = (h.get("CodigoTarifaIVA") or "").strip()
    tarifa_txt = (h.get("Tarifa") or "").strip()
    factor_txt = (h.get("FactorCalculoIVA") or "").strip()

    if declara_surtido:
        if tarifa_cod:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«CodigoTarifaIVA» must not be used when assortment/package/combo detail is present; "
                    "tax is taken from component lines (annex p. 38 / XSD)."
                )
                % {"path": path_imp}
            )
        if tarifa_txt:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Tarifa» must not be used when assortment/package/combo detail is present; "
                    "tax is taken from component lines (annex p. 38 / XSD)."
                )
                % {"path": path_imp}
            )
    else:
        if cod in {"01", "07"}:
            if len(tarifa_cod) != 2 or tarifa_cod not in CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/With tax code %(cod)s, «CodigoTarifaIVA» is mandatory and must comply with "
                        "Note 8.1 (received: %(tc)r)."
                    )
                    % {"path": path_imp, "cod": cod, "tc": tarifa_cod}
                )
        elif tarifa_cod:
            if len(tarifa_cod) != 2 or tarifa_cod not in CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR:
                raise ErrorValidacionReglasHacienda(
                    _("%(path)s/«CodigoTarifaIVA» «%(tc)s» is not valid (Note 8.1).")
                    % {"path": path_imp, "tc": tarifa_cod}
                )

        if _impuesto_requiere_tarifa(cod):
            if not tarifa_txt:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«Tarifa» is mandatory when «Codigo» is %(cod)s (annex p. 38)."
                    )
                    % {"path": path_imp, "cod": cod}
                )
            tarifa = _parse_decimal(tarifa_txt)
            if tarifa is None:
                raise ErrorValidacionReglasHacienda(
                    _("%(path)s/«Tarifa» must be a valid decimal (annex p. 38).") % {"path": path_imp}
                )
            _validar_escala_decimal(
                tarifa,
                path_imp,
                "Tarifa",
                _MAX_ENTEROS_TARIFA,
                _MAX_DECIMALES_TARIFA,
                "annex p. 38 / XSD",
            )
            if cod == "12":
                centavos = Decimal("0.01")
                if tarifa.quantize(centavos, rounding=ROUND_HALF_UP) != _TARIFA_CEMENTO_PORCIENTO.quantize(centavos):
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/For cement tax (code 12), «Tarifa» must be %(pct)s %% (annex p. 38)."
                        )
                        % {"path": path_imp, "pct": _TARIFA_CEMENTO_PORCIENTO}
                    )
            if cod in {"01", "07"} and tarifa_cod:
                permitidas = tarifas_iva_xml_nota_8_1_permitidas_por_codigo(tarifa_cod)
                centavos = Decimal("0.01")
                tarifa_cuantizada = tarifa.quantize(centavos, rounding=ROUND_HALF_UP)
                if permitidas and tarifa_cuantizada not in permitidas:
                    valores = ", ".join(str(v) for v in sorted(permitidas, key=float))
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«Tarifa» (%(t)s) must be one of the allowed rates for «CodigoTarifaIVA» "
                            "%(tc)s (allowed: %(permitidas)s; Note 8.1 / account.tax)."
                        )
                        % {"path": path_imp, "t": tarifa, "tc": tarifa_cod, "permitidas": valores}
                    )

    if cod == "08":
        if not factor_txt:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«FactorCalculoIVA» is mandatory when «Codigo» is 08 (used-goods VAT factor; annex p. 39)."
                )
                % {"path": path_imp}
            )
        factor = _parse_decimal(factor_txt)
        if factor is None or factor <= 0:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«FactorCalculoIVA» must be a positive decimal (annex p. 39).") % {"path": path_imp}
            )
        _validar_escala_decimal(
            factor,
            path_imp,
            "FactorCalculoIVA",
            _MAX_ENTEROS_FACTOR_IVA,
            _MAX_DECIMALES_FACTOR_IVA,
            "annex p. 39 / XSD",
        )
    elif factor_txt:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«FactorCalculoIVA» only applies when «Codigo» is 08 (annex p. 39).") % {"path": path_imp}
        )

    nodos_datos = _hijos_directos_por_nombre(nodo, "DatosImpuestoEspecifico")
    datos_presente = bool(nodos_datos and list(nodos_datos[0]))

    if doc in {"FEE", "FEC", "REP"} and datos_presente:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«DatosImpuestoEspecifico» does not apply to document type %(dtype)s (annex p. 39)."
            )
            % {"path": path_imp, "dtype": doc}
        )

    if cod in {"03", "04", "05", "06"}:
        if doc in {"FEE", "FEC", "REP"}:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/Tax code %(cod)s (specific goods) is not supported on this document type per annex p. 39."
                )
                % {"path": path_imp, "cod": cod}
            )
        if declara_surtido:
            if datos_presente:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«DatosImpuestoEspecifico» must not be sent on this parent «Impuesto» when "
                        "«DetalleSurtido» is present; for Note 8 code %(cod)s, «ImpuestoUnidad», "
                        "«VolumenUnidadConsumo» and related amounts are taken from component lines "
                        "(annex pp. 39–41)."
                    )
                    % {"path": path_imp, "cod": cod}
                )
        else:
            if not datos_presente:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«DatosImpuestoEspecifico» is mandatory when «Codigo» is %(cod)s (Note 8; annex p. 39)."
                    )
                    % {"path": path_imp, "cod": cod}
                )
            datos = nodos_datos[0]
            hd = _hijos_directos_texto(datos)

            cant_txt = (hd.get("CantidadUnidadMedida") or "").strip()
            imp_u_txt = (hd.get("ImpuestoUnidad") or "").strip()

            if cod == "03" or cod in {"04", "05", "06"}:
                if not cant_txt:
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«DatosImpuestoEspecifico/CantidadUnidadMedida» is mandatory when «Codigo» is %(cod)s "
                            "(annex p. 39–40)."
                        )
                        % {"path": path_imp, "cod": cod}
                    )
                cant = _parse_decimal(cant_txt)
                if cant is None or cant <= 0:
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«CantidadUnidadMedida» must be a positive decimal (annex p. 39)."
                        )
                        % {"path": path_imp}
                    )
                _validar_escala_decimal(
                    cant,
                    path_imp,
                    "CantidadUnidadMedida",
                    _MAX_ENTEROS_CANT_UM,
                    _MAX_DECIMALES_CANT_UM,
                    "annex p. 39 / XSD",
                )

            if cod == "04":
                porc_txt = (hd.get("Porcentaje") or "").strip()
                prop_txt = (hd.get("Proporcion") or "").strip()
                if not porc_txt:
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«DatosImpuestoEspecifico/Porcentaje» is mandatory when «Codigo» is 04 "
                            "(annex p. 40)."
                        )
                        % {"path": path_imp}
                    )
                if not prop_txt:
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«DatosImpuestoEspecifico/Proporcion» is mandatory when «Codigo» is 04 "
                            "(annex p. 40)."
                        )
                        % {"path": path_imp}
                    )
                porc = _parse_decimal(porc_txt)
                prop = _parse_decimal(prop_txt)
                if porc is None or prop is None:
                    raise ErrorValidacionReglasHacienda(
                        _("%(path)s/«Porcentaje» and «Proporcion» must be valid decimals (annex p. 40).")
                        % {"path": path_imp}
                    )
                _validar_escala_decimal(
                    porc,
                    path_imp,
                    "Porcentaje",
                    _MAX_ENTEROS_PORCENTAJE,
                    _MAX_DECIMALES_PORCENTAJE,
                    "annex p. 40 / XSD",
                )
                _validar_escala_decimal(
                    prop,
                    path_imp,
                    "Proporcion",
                    _MAX_ENTEROS_PROPORCION,
                    _MAX_DECIMALES_PROPORCION,
                    "annex p. 40 / XSD",
                )
                q_prop = Decimal("0.00001")
                esperado_prop = (cant * porc / Decimal("100")).quantize(q_prop, rounding=ROUND_HALF_UP)
                recibido_prop = prop.quantize(q_prop, rounding=ROUND_HALF_UP)
                if (esperado_prop - recibido_prop).copy_abs() > _TOLERANCIA_PROPORCION:
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«Proporcion» must equal «CantidadUnidadMedida» × «Porcentaje» / 100 "
                            "(expected %(exp)s, received %(got)s; annex p. 40)."
                        )
                        % {"path": path_imp, "exp": esperado_prop, "got": recibido_prop}
                    )

            if cod == "05":
                vol_txt = (hd.get("VolumenUnidadConsumo") or "").strip()
                if not vol_txt:
                    raise ErrorValidacionReglasHacienda(
                        _(
                            "%(path)s/«DatosImpuestoEspecifico/VolumenUnidadConsumo» is mandatory when «Codigo» is 05 "
                            "(annex p. 39–40)."
                        )
                        % {"path": path_imp}
                    )
                vol = _parse_decimal(vol_txt)
                if vol is None or vol <= 0:
                    raise ErrorValidacionReglasHacienda(
                        _("%(path)s/«VolumenUnidadConsumo» must be a positive decimal (annex p. 39).")
                        % {"path": path_imp}
                    )
                _validar_escala_decimal(
                    vol,
                    path_imp,
                    "VolumenUnidadConsumo",
                    _MAX_ENTEROS_VOLUMEN,
                    _MAX_DECIMALES_VOLUMEN,
                    "annex p. 39 / XSD",
                )
            elif (hd.get("VolumenUnidadConsumo") or "").strip():
                raise ErrorValidacionReglasHacienda(
                    _("%(path)s/«VolumenUnidadConsumo» only applies when «Codigo» is 05 (annex p. 39).")
                    % {"path": path_imp}
                )

            if not imp_u_txt:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«DatosImpuestoEspecifico/ImpuestoUnidad» is mandatory when «Codigo» is %(cod)s "
                        "(Note 8; annex p. 39)."
                    )
                    % {"path": path_imp, "cod": cod}
                )
            imp_u = _parse_decimal(imp_u_txt)
            if imp_u is None or imp_u <= 0:
                raise ErrorValidacionReglasHacienda(
                    _("%(path)s/«ImpuestoUnidad» must be a positive decimal (annex p. 39).") % {"path": path_imp}
                )
            _validar_escala_decimal(
                imp_u,
                path_imp,
                "ImpuestoUnidad",
                _MAX_ENTEROS_IMPUESTO_UNIDAD,
                _MAX_DECIMALES_IMPUESTO_UNIDAD,
                "annex p. 39 / XSD",
            )
    elif datos_presente:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«DatosImpuestoEspecifico» only applies to tax codes 03, 04, 05 or 06 (Note 8; annex p. 39)."
            )
            % {"path": path_imp}
        )

    monto_txt = (h.get("Monto") or "").strip()
    if not monto_txt:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Monto» (tax amount) is mandatory (XSD / annex p. 37).") % {"path": path_imp}
        )
    monto = _parse_decimal(monto_txt)
    if monto is None or not monto.is_finite():
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Monto» must be a valid finite decimal (annex p. 37).") % {"path": path_imp}
        )
    _validar_escala_decimal(
        monto,
        path_imp,
        "Monto",
        _MAX_ENTEROS_MONTO_IMPUESTO,
        _MAX_DECIMALES_MONTO_IMPUESTO,
        "annex p. 37 / XSD DecimalDineroType",
    )
    if not declara_surtido:
        _validar_coherencia_monto_impuesto_anexo_p42(linea, doc, path_imp, cod, monto, h)


def _validar_impuestos_linea(
    linea: _Element,
    doc: str,
    line_index: int,
    condicion_venta: str,
) -> None:
    impuestos = _hijos_directos_por_nombre(linea, "Impuesto")
    declara_surtido = _linea_declara_surtido(linea)

    if doc in _TIPOS_CON_IMPUESTO_MINIMO_UNO and not impuestos:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/At least one «Impuesto» is required (annex p. 37).") % {"path": _line_path(doc, line_index)}
        )

    if doc == "REP" and condicion_venta in {"08", "10"} and not impuestos:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/At least one «Impuesto» is required for REP when «CondicionVenta» is %(cv)s "
                "(Note 5; annex p. 37)."
            )
            % {"path": _line_path(doc, line_index), "cv": condicion_venta}
        )

    if len(impuestos) > _MAX_REPETICIONES_IMPUESTO_LINEA:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Impuesto» allows at most %(max)s repetitions (XSD).")
            % {"path": _line_path(doc, line_index), "max": _MAX_REPETICIONES_IMPUESTO_LINEA}
        )

    for ii, nodo in enumerate(impuestos, start=1):
        _validar_un_impuesto(nodo, linea, doc, line_index, ii, declara_surtido)
    if declara_surtido:
        _validar_agregacion_monto_impuesto_padre_con_surtido(linea, doc, line_index, impuestos)


def _validar_una_linea_pp37_40(
    linea: _Element,
    doc: str,
    line_index: int,
    condicion_venta: str,
) -> None:
    _validar_base_imponible_linea(linea, doc, line_index)
    _validar_impuestos_linea(linea, doc, line_index, condicion_venta)


def aplicar_validacion_linea_detalle_pp37_40_hacienda_v44(raiz: _Element) -> None:
    """
    Annex pp. 37–42 — «BaseImponible», «Impuesto» chain (Note 8, 8.1), specific-tax data, cement rate, «Monto» checks.
    """
    doc, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    if not doc or not lineas:
        return
    condicion_venta = _obtener_condicion_venta_raiz(raiz)
    for line_index, linea in enumerate(lineas, start=1):
        _validar_una_linea_pp37_40(linea, doc, line_index, condicion_venta)
