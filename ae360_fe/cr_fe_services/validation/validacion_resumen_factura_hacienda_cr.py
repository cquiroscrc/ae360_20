# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — ResumenFactura, TotalDesgloseImpuesto y MedioPago (pp. 50–56)."""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING, NamedTuple

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
    _nombre_local,
    _primer_hijo_elemento,
    mapeo_raiz_a_tipo_documento,
)
from .contexto_validacion_fe_v44 import codigo_catalogo_fe_valido
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz
from .validacion_linea_detalle_campos_producto_hacienda_cr import _contar_digitos_enteros_y_decimales

if TYPE_CHECKING:
    from lxml.etree import _Element

_TOLERANCIA_DINERO = Decimal("0.00002")
_MAX_MEDIO_PAGO = 4
_RE_MONEDA = re.compile(r"^[A-Z]{3}$")

_COND_MEDIO_PAGO: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 1,
}
_COND_TOTAL_IVA_DEVUELTO: dict[str, int] = {
    "FE": 2,
    "FEE": 4,
    "FEC": 4,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_TOTAL_IMP_ASUMIDO: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_TOTAL_OTROS_CARGOS: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}


class _ClaveDesglose(NamedTuple):
    codigo: str
    codigo_tarifa: str | None


def _parse_decimal(texto: str) -> Decimal | None:
    t = (texto or "").strip()
    if not t:
        return None
    try:
        v = Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _cerca(a: Decimal, b: Decimal) -> bool:
    q = Decimal("0.00001")
    return (a.quantize(q, rounding=ROUND_HALF_UP) - b.quantize(q, rounding=ROUND_HALF_UP)).copy_abs() <= _TOLERANCIA_DINERO


def _validar_escala_dinero(valor: Decimal, path: str, etiqueta: str) -> None:
    enteros, decimales = _contar_digitos_enteros_y_decimales(valor)
    if enteros > 13 or decimales > 5:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«%(tag)s» permite como máximo 13 dígitos enteros y 5 decimales.")
            % {"path": path, "tag": etiqueta}
        )


def _validar_codigo_tipo_moneda(nodo: _Element | None, tipo_doc: str) -> None:
    path = f"[{tipo_doc}] «ResumenFactura/CodigoTipoMoneda»"
    if nodo is None:
        raise ErrorValidacionReglasHacienda(_("%(path)s es obligatorio (condición 1).") % {"path": path})
    hijos = _hijos_directos_texto(nodo)
    moneda = hijos.get("CodigoMoneda", "")
    if not moneda or not _RE_MONEDA.match(moneda):
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«CodigoMoneda» debe ser un código ISO 4217 de 3 letras (recibido: %(val)r).")
            % {"path": path, "val": moneda}
        )
    tipo_cambio = _parse_decimal(hijos.get("TipoCambio", ""))
    if tipo_cambio is None or tipo_cambio <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«TipoCambio» debe ser un decimal mayor a cero.") % {"path": path}
        )
    if moneda == "CRC" and not _cerca(tipo_cambio, Decimal("1")):
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«TipoCambio» debe ser 1 cuando «CodigoMoneda» es CRC.") % {"path": path}
        )


def _acumular_desglose_desde_lineas(raiz: _Element) -> dict[_ClaveDesglose, Decimal]:
    acumulador: dict[_ClaveDesglose, Decimal] = defaultdict(Decimal)
    _tipo, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    for linea in lineas:
        for impuesto in _hijos_directos_por_nombre(linea, "Impuesto"):
            hi = _hijos_directos_texto(impuesto)
            codigo = hi.get("Codigo", "").strip()
            if not codigo:
                continue
            monto = _parse_decimal(hi.get("Monto", ""))
            if monto is None:
                continue
            exoneraciones = _hijos_directos_por_nombre(impuesto, "Exoneracion")
            if exoneraciones:
                monto_ex = _parse_decimal(_hijos_directos_texto(exoneraciones[0]).get("MontoExoneracion", ""))
                if monto_ex is not None:
                    monto -= monto_ex
            tarifa = hi.get("CodigoTarifaIVA", "").strip() or None
            if codigo not in ("01", "07"):
                tarifa = None
            clave = _ClaveDesglose(codigo, tarifa if tarifa else None)
            acumulador[clave] += monto
    return dict(acumulador)


def _sumar_impuesto_neto_lineas(raiz: _Element) -> Decimal:
    total = Decimal("0")
    _tipo, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    for linea in lineas:
        h = _hijos_directos_texto(linea)
        neto = _parse_decimal(h.get("ImpuestoNeto", ""))
        if neto is not None:
            total += neto
            continue
        for impuesto in _hijos_directos_por_nombre(linea, "Impuesto"):
            hi = _hijos_directos_texto(impuesto)
            monto = _parse_decimal(hi.get("Monto", ""))
            if monto is None:
                continue
            exoneraciones = _hijos_directos_por_nombre(impuesto, "Exoneracion")
            if exoneraciones:
                monto_ex = _parse_decimal(_hijos_directos_texto(exoneraciones[0]).get("MontoExoneracion", ""))
                if monto_ex is not None:
                    monto -= monto_ex
            total += monto
        asumido = _parse_decimal(h.get("ImpuestoAsumidoEmisorFabrica", ""))
        if asumido is not None:
            total -= asumido
    return total


def _sumar_monto_total_linea(raiz: _Element) -> Decimal:
    total = Decimal("0")
    _tipo, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    for linea in lineas:
        mtl = _parse_decimal(_hijos_directos_texto(linea).get("MontoTotalLinea", ""))
        if mtl is not None:
            total += mtl
    return total


def _sumar_impuesto_asumido_lineas(raiz: _Element) -> Decimal:
    total = Decimal("0")
    _tipo, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    for linea in lineas:
        asumido = _parse_decimal(_hijos_directos_texto(linea).get("ImpuestoAsumidoEmisorFabrica", ""))
        if asumido is not None:
            total += asumido
    return total


def _sumar_otros_cargos(raiz: _Element) -> Decimal:
    total = Decimal("0")
    for nodo in _hijos_directos_por_nombre(raiz, "OtrosCargos"):
        monto = _parse_decimal(_hijos_directos_texto(nodo).get("MontoCargo", ""))
        if monto is not None:
            total += monto
    return total


def _obtener_decimal_resumen(
    h_resumen: dict[str, str], tipo_doc: str, etiqueta: str, cond: int
) -> Decimal | None:
    path = f"[{tipo_doc}] «ResumenFactura/{etiqueta}»"
    presente = etiqueta in h_resumen
    valor = _parse_decimal(h_resumen.get(etiqueta, ""))
    if cond == 4:
        if presente:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s no debe presentarse (condición 4: no aplica).") % {"path": path}
            )
        return None
    if cond == 1 and valor is None:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s es obligatorio (condición 1).") % {"path": path}
        )
    if presente and valor is None:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s contiene un decimal inválido.") % {"path": path}
        )
    if valor is not None:
        if valor < 0:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s debe ser mayor o igual a cero.") % {"path": path}
            )
        _validar_escala_dinero(valor, f"[{tipo_doc}] «ResumenFactura»", etiqueta)
    return valor


def _validar_total_desglose(
    resumen: _Element,
    tipo_doc: str,
    esperado: dict[_ClaveDesglose, Decimal],
) -> None:
    nodos = _hijos_directos_por_nombre(resumen, "TotalDesgloseImpuesto")
    encontrado: dict[_ClaveDesglose, Decimal] = {}
    for nodo in nodos:
        h = _hijos_directos_texto(nodo)
        codigo = h.get("Codigo", "").strip()
        tarifa = h.get("CodigoTarifaIVA", "").strip() or None
        if codigo not in ("01", "07"):
            tarifa = None
        monto = _parse_decimal(h.get("TotalMontoImpuesto", ""))
        if not codigo or monto is None:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «ResumenFactura/TotalDesgloseImpuesto» requires «Codigo» and «TotalMontoImpuesto».")
                % {"doc": tipo_doc}
            )
        clave = _ClaveDesglose(codigo, tarifa)
        encontrado[clave] = encontrado.get(clave, Decimal("0")) + monto

    if not esperado and not encontrado:
        return
    if esperado and not encontrado:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «ResumenFactura/TotalDesgloseImpuesto» es obligatorio cuando existen "
                "impuestos en líneas de detalle (anexo v4.4)."
            )
            % {"doc": tipo_doc}
        )
    for clave, monto_esperado in sorted(esperado.items(), key=lambda x: (x[0].codigo, x[0].codigo_tarifa or "")):
        monto_xml = encontrado.get(clave)
        if monto_xml is None or not _cerca(monto_xml, monto_esperado):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «TotalDesgloseImpuesto» para código %(cod)s tarifa %(tar)s "
                    "debe ser ≈ %(exp)s (XML: %(xml)s)."
                )
                % {
                    "doc": tipo_doc,
                    "cod": clave.codigo,
                    "tar": clave.codigo_tarifa or "—",
                    "exp": monto_esperado,
                    "xml": monto_xml,
                }
            )


def _validar_medio_pago(resumen: _Element, tipo_doc: str) -> None:
    cond = _COND_MEDIO_PAGO[tipo_doc]
    medios = _hijos_directos_por_nombre(resumen, "MedioPago")
    if cond == 1 and not medios:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «ResumenFactura/MedioPago» es obligatorio en REP (condición 1).")
            % {"doc": tipo_doc}
        )
    if len(medios) > _MAX_MEDIO_PAGO:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «ResumenFactura/MedioPago» permite como máximo %(max)s bloques (recibidos: %(n)s).")
            % {"doc": tipo_doc, "max": _MAX_MEDIO_PAGO, "n": len(medios)}
        )
    if len(medios) > 1:
        for indice, nodo in enumerate(medios, start=1):
            h = _hijos_directos_texto(nodo)
            if not h.get("TotalMedioPago", "").strip():
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] «ResumenFactura/MedioPago[%(i)s]/TotalMedioPago» es obligatorio "
                        "cuando se declara más de un medio de pago."
                    )
                    % {"doc": tipo_doc, "i": indice}
                )

    for indice, nodo in enumerate(medios, start=1):
        path = f"[{tipo_doc}] «ResumenFactura/MedioPago[{indice}]»"
        h = _hijos_directos_texto(nodo)
        tipo = h.get("TipoMedioPago", "").strip()
        if not tipo:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«TipoMedioPago» es obligatorio cuando el bloque «MedioPago» está presente.")
                % {"path": path}
            )
        if tipo and not codigo_catalogo_fe_valido("medio_pago", tipo):
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«TipoMedioPago» %(val)r no corresponde a un código válido de la Nota 11.")
                % {"path": path, "val": tipo}
            )
        if tipo == "99":
            otros = h.get("MedioPagoOtros", "")
            n = len(otros)
            if n < 3 or n > 100:
                raise ErrorValidacionReglasHacienda(
                    _("%(path)s/«MedioPagoOtros» debe tener entre 3 y 100 caracteres cuando «TipoMedioPago» es '99'.")
                    % {"path": path}
                )
        total_mp = _parse_decimal(h.get("TotalMedioPago", ""))
        if total_mp is not None and total_mp <= 0:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«TotalMedioPago» debe ser mayor a cero cuando está presente.") % {"path": path}
            )


def aplicar_validacion_resumen_factura_v44(raiz: _Element) -> None:
    """
    ResumenFactura (pp. 50–56): moneda, totales, desglose de impuesto y medios de pago.

    Verifica coherencia de agregados con las líneas cuando existe «DetalleServicio».
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    resumen = _primer_hijo_elemento(raiz, "ResumenFactura")
    if resumen is None:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «ResumenFactura» es obligatorio (condición 1).") % {"doc": tipo_doc}
        )

    _validar_codigo_tipo_moneda(_primer_hijo_elemento(resumen, "CodigoTipoMoneda"), tipo_doc)
    h_resumen = _hijos_directos_texto(resumen)

    total_serv_grav = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalServGravados", 2) or Decimal("0")
    total_serv_ex = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalServExentos", 2) or Decimal("0")
    total_serv_exon = _obtener_decimal_resumen(
        h_resumen, tipo_doc, "TotalServExonerado", 4 if tipo_doc in ("FEE", "REP") else 2
    ) or Decimal("0")
    total_serv_ns = _obtener_decimal_resumen(
        h_resumen, tipo_doc, "TotalServNoSujeto", 4 if tipo_doc in ("FEE", "REP") else 2
    ) or Decimal("0")
    total_merc_grav = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalMercanciasGravadas", 2) or Decimal("0")
    total_merc_ex = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalMercanciasExentas", 2) or Decimal("0")
    total_merc_exon = _obtener_decimal_resumen(
        h_resumen, tipo_doc, "TotalMercExonerada", 4 if tipo_doc in ("FEE", "REP") else 2
    ) or Decimal("0")
    total_merc_ns = _obtener_decimal_resumen(
        h_resumen, tipo_doc, "TotalMercNoSujeta", 4 if tipo_doc in ("FEE", "REP") else 2
    ) or Decimal("0")

    total_gravado = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalGravado", 4 if tipo_doc == "REP" else 2) or Decimal("0")
    total_exento = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalExento", 4 if tipo_doc == "REP" else 2) or Decimal("0")
    total_exonerado = _obtener_decimal_resumen(
        h_resumen, tipo_doc, "TotalExonerado", 4 if tipo_doc in ("FEE", "REP") else 2
    ) or Decimal("0")
    total_no_sujeto = _obtener_decimal_resumen(
        h_resumen, tipo_doc, "TotalNoSujeto", 4 if tipo_doc in ("FEE", "REP") else 2
    ) or Decimal("0")

    total_venta = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalVenta", 1) or Decimal("0")
    total_descuentos = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalDescuentos", 4 if tipo_doc == "REP" else 2) or Decimal("0")
    total_venta_neta = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalVentaNeta", 1) or Decimal("0")
    total_impuesto_xml = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalImpuesto", 2)
    total_asumido = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalImpAsumEmisorFabrica", _COND_TOTAL_IMP_ASUMIDO[tipo_doc]) or Decimal("0")
    total_iva_dev = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalIVADevuelto", _COND_TOTAL_IVA_DEVUELTO[tipo_doc]) or Decimal("0")
    total_otros = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalOtrosCargos", _COND_TOTAL_OTROS_CARGOS[tipo_doc]) or Decimal("0")
    total_comprobante = _obtener_decimal_resumen(h_resumen, tipo_doc, "TotalComprobante", 1) or Decimal("0")

    esperado_total_gravado = total_serv_grav + total_merc_grav
    if h_resumen.get("TotalGravado", "").strip() and not _cerca(total_gravado, esperado_total_gravado):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «TotalGravado» debe ser igual a «TotalServGravados» + «TotalMercanciasGravadas».")
            % {"doc": tipo_doc}
        )
    esperado_total_exento = total_serv_ex + total_merc_ex
    if h_resumen.get("TotalExento", "").strip() and not _cerca(total_exento, esperado_total_exento):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «TotalExento» debe ser igual a «TotalServExentos» + «TotalMercanciasExentas».")
            % {"doc": tipo_doc}
        )
    esperado_total_exonerado = total_serv_exon + total_merc_exon
    if h_resumen.get("TotalExonerado", "").strip() and not _cerca(total_exonerado, esperado_total_exonerado):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «TotalExonerado» debe ser igual a «TotalServExonerado» + «TotalMercExonerada».")
            % {"doc": tipo_doc}
        )
    esperado_total_no_sujeto = total_serv_ns + total_merc_ns
    if h_resumen.get("TotalNoSujeto", "").strip() and not _cerca(total_no_sujeto, esperado_total_no_sujeto):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «TotalNoSujeto» debe ser igual a «TotalServNoSujeto» + «TotalMercNoSujeta».")
            % {"doc": tipo_doc}
        )

    esperado_total_venta = total_gravado + total_exento + total_exonerado + total_no_sujeto
    if tipo_doc == "REP":
        esperado_total_venta = _sumar_monto_total_linea(raiz)
    if not _cerca(total_venta, esperado_total_venta):
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «TotalVenta» (%(tv)s) debe ser ≈ %(exp)s.") % {"doc": tipo_doc, "tv": total_venta, "exp": esperado_total_venta}
        )

    esperado_neta = total_venta - total_descuentos
    if not _cerca(total_venta_neta, esperado_neta):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «TotalVentaNeta» (%(net)s) debe ser igual a «TotalVenta» − «TotalDescuentos» "
                "(esperado ≈ %(exp)s)."
            )
            % {"doc": tipo_doc, "net": total_venta_neta, "exp": esperado_neta}
        )

    esperado_comprobante = total_venta_neta + (total_impuesto_xml or Decimal("0")) + total_otros - total_iva_dev
    if tipo_doc == "REP":
        esperado_comprobante = total_venta
    if not _cerca(total_comprobante, esperado_comprobante):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «TotalComprobante» (%(tc)s) debe ser igual a «TotalVentaNeta» + «TotalImpuesto» "
                "+ «TotalOtrosCargos» − «TotalIVADevuelto» (esperado ≈ %(exp)s)."
            )
            % {"doc": tipo_doc, "tc": total_comprobante, "exp": esperado_comprobante}
        )

    lineas = listar_lineas_detalle_servicio_por_raiz(raiz)[1]
    if lineas:
        suma_mtl = _sumar_monto_total_linea(raiz)
        if suma_mtl and not _cerca(suma_mtl, total_comprobante):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] La suma de «MontoTotalLinea» (%(sum)s) debe coincidir con «TotalComprobante» (%(tc)s)."
                )
                % {"doc": tipo_doc, "sum": suma_mtl, "tc": total_comprobante}
            )
        if total_impuesto_xml is not None:
            suma_neto = _sumar_impuesto_neto_lineas(raiz)
            if suma_neto and not _cerca(suma_neto, total_impuesto_xml):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] La suma de «ImpuestoNeto» en líneas (%(sum)s) debe coincidir con «TotalImpuesto» (%(ti)s)."
                    )
                    % {"doc": tipo_doc, "sum": suma_neto, "ti": total_impuesto_xml}
                )
        _validar_total_desglose(resumen, tipo_doc, _acumular_desglose_desde_lineas(raiz))
        if h_resumen.get("TotalImpAsumEmisorFabrica", "").strip():
            asumido_lineas = _sumar_impuesto_asumido_lineas(raiz)
            if not _cerca(total_asumido, asumido_lineas):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] «TotalImpAsumEmisorFabrica» (%(xml)s) debe coincidir con la suma en líneas (%(sum)s)."
                    )
                    % {"doc": tipo_doc, "xml": total_asumido, "sum": asumido_lineas}
                )

    if h_resumen.get("TotalOtrosCargos", "").strip():
        suma_otros = _sumar_otros_cargos(raiz)
        if not _cerca(total_otros, suma_otros):
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «TotalOtrosCargos» (%(xml)s) debe coincidir con la suma de «OtrosCargos/MontoCargo» (%(sum)s).")
                % {"doc": tipo_doc, "xml": total_otros, "sum": suma_otros}
            )

    _validar_medio_pago(resumen, tipo_doc)
    condicion_venta = (_hijos_directos_texto(raiz).get("CondicionVenta") or "").strip()
    medios = _hijos_directos_por_nombre(resumen, "MedioPago")
    if not medios and tipo_doc != "REP" and condicion_venta not in {"02", "08", "10"}:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «ResumenFactura/MedioPago» es obligatorio salvo que «CondicionVenta» sea 02, 08 o 10."
            )
            % {"doc": tipo_doc}
        )
    if len(medios) > 1:
        suma_medios = Decimal("0")
        for nodo in medios:
            total_mp = _parse_decimal(_hijos_directos_texto(nodo).get("TotalMedioPago", ""))
            if total_mp is not None:
                suma_medios += total_mp
        if not _cerca(suma_medios, total_comprobante):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] La suma de «MedioPago/TotalMedioPago» (%(sum)s) debe coincidir con «TotalComprobante» (%(tc)s)."
                )
                % {"doc": tipo_doc, "sum": suma_medios, "tc": total_comprobante}
            )
