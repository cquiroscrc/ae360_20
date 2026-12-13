# -*- coding: utf-8 -*-
"""Bloque fiscal de «LineaDetalle» v4.4 compartido entre comprobantes con DetalleServicio."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, NamedTuple
from xml.etree import ElementTree as ET

from odoo import _
from odoo.exceptions import UserError

from ..validation.catalogos_fe_hacienda_cr import (
    codigo_tarifa_iva_nota_8_1_desde_porcentaje,
    porcentaje_tarifa_xml_esperado_nota_8_1,
)
from ..utils.decimal_hacienda_cr import formato_monto_xml_cr

# Perfil XSD del cierre de línea (Impuesto → ImpuestoNeto → MontoTotalLinea).
# FEE (exportación) y REP usan otra forma de línea; no aplican aquí.
PERFIL_CIERRE_LINEA_DETALLE_V44: dict[str, dict[str, bool]] = {
    "FE": {"incluir_impuesto_asumido_fabrica": True},
    "NC": {"incluir_impuesto_asumido_fabrica": True},
    "ND": {"incluir_impuesto_asumido_fabrica": True},
    "TE": {"incluir_impuesto_asumido_fabrica": True},
    "FEC": {"incluir_impuesto_asumido_fabrica": False},
}


def perfil_cierre_linea_detalle(tipo_validacion_fe: str) -> dict[str, bool]:
    """Devuelve flags XSD para el cierre fiscal de la línea (por código FE/NC/ND/TE/FEC)."""
    return PERFIL_CIERRE_LINEA_DETALLE_V44.get(
        (tipo_validacion_fe or "FE").strip(),
        PERFIL_CIERRE_LINEA_DETALLE_V44["FE"],
    )


def _subelemento_texto(padre: ET.Element, nombre: str, texto: str | int | float | Decimal) -> None:
    elemento = ET.SubElement(padre, nombre)
    elemento.text = str(texto).strip()


def _monto_positivo(valor: Decimal | str | float) -> Decimal:
    return abs(Decimal(str(valor)))


class ClaveDesgloseImpuesto(NamedTuple):
    codigo: str
    codigo_tarifa: str | None


def acumular_desglose_impuesto_linea(
    acumulador: dict[ClaveDesgloseImpuesto, Decimal],
    impuesto,
    monto: Decimal,
) -> None:
    """Suma montos por código (+ tarifa IVA) para TotalDesgloseImpuesto del resumen."""
    codigo = (impuesto.l10n_cr_codigo_impuesto or "01").strip()
    tarifa = _resolver_codigo_tarifa_iva(impuesto) if codigo in ("01", "07") else None
    clave = ClaveDesgloseImpuesto(codigo, tarifa)
    acumulador[clave] = acumulador.get(clave, Decimal("0")) + monto


def agregar_total_desglose_impuesto_resumen(
    resumen: ET.Element,
    acumulador: dict[ClaveDesgloseImpuesto, Decimal],
) -> None:
    """Nodo obligatorio en v4.4 cuando hay Impuesto en líneas de detalle."""
    if not acumulador:
        return
    claves = sorted(acumulador.keys(), key=lambda item: (item.codigo, item.codigo_tarifa or ""))
    for clave in claves:
        total = acumulador[clave]
        nodo = ET.SubElement(resumen, "TotalDesgloseImpuesto")
        _subelemento_texto(nodo, "Codigo", clave.codigo)
        if clave.codigo in ("01", "07") and clave.codigo_tarifa:
            _subelemento_texto(nodo, "CodigoTarifaIVA", clave.codigo_tarifa)
        _subelemento_texto(nodo, "TotalMontoImpuesto", formato_monto_xml_cr(total))


def _resolver_codigo_tarifa_iva(impuesto) -> str:
    codigo = (impuesto.l10n_cr_codigo_tarifa or "").strip()
    if codigo:
        return codigo.zfill(2)[-2:]
    inferido = codigo_tarifa_iva_nota_8_1_desde_porcentaje(Decimal(str(impuesto.amount)))
    return inferido or "08"


def _impuesto_linea_xml(padre_linea: ET.Element, monto_impuesto: Decimal, impuesto) -> None:
    nodo = ET.SubElement(padre_linea, "Impuesto")
    codigo = (impuesto.l10n_cr_codigo_impuesto or "01").strip()
    _subelemento_texto(nodo, "Codigo", codigo)
    if codigo in ("01", "07"):
        tarifa_cod = _resolver_codigo_tarifa_iva(impuesto)
        _subelemento_texto(nodo, "CodigoTarifaIVA", tarifa_cod)
        porcentaje_catalogo = porcentaje_tarifa_xml_esperado_nota_8_1(tarifa_cod)
        porcentaje = (
            porcentaje_catalogo
            if porcentaje_catalogo is not None
            else Decimal(str(impuesto.amount))
        )
        _subelemento_texto(nodo, "Tarifa", formato_monto_xml_cr(abs(porcentaje)))
    _subelemento_texto(nodo, "Monto", formato_monto_xml_cr(monto_impuesto))


def _montos_impuesto_por_linea(linea, subtotal: Decimal, impuestos_linea) -> dict[int, Decimal]:
    monto_iva_linea = _monto_positivo(
        Decimal(str(linea.price_total)) - Decimal(str(linea.price_subtotal))
    )
    if len(impuestos_linea) == 1:
        return {impuestos_linea[0].id: monto_iva_linea}
    montos: dict[int, Decimal] = {}
    restante = monto_iva_linea
    for impuesto in impuestos_linea[:-1]:
        if impuesto.amount_type == "percent":
            monto_parcial = _monto_positivo(subtotal * Decimal(str(impuesto.amount)) / Decimal("100"))
        else:
            monto_parcial = Decimal("0")
        montos[impuesto.id] = monto_parcial
        restante -= monto_parcial
    montos[impuestos_linea[-1].id] = _monto_positivo(restante)
    return montos


def agregar_impuestos_y_cierre_linea_detalle(
    linea_xml: ET.Element,
    linea_movimiento,
    subtotal: Decimal,
    *,
    tipo_validacion_fe: str = "FE",
    acumulador_desglose: dict[ClaveDesgloseImpuesto, Decimal] | None = None,
) -> Decimal:
    """
    Completa «Impuesto», «ImpuestoNeto» y «MontoTotalLinea» según XSD v4.4.

    Devuelve el impuesto neto de la línea para acumular en el resumen.
    """
    impuestos_linea = linea_movimiento.tax_ids.filtered(lambda t: t.amount_type != "group")
    if not impuestos_linea:
        raise UserError(
            _("La línea «%s» no tiene impuestos configurados.") % linea_movimiento.name
        )
    perfil = perfil_cierre_linea_detalle(tipo_validacion_fe)
    montos_por_impuesto = _montos_impuesto_por_linea(linea_movimiento, subtotal, impuestos_linea)
    impuesto_neto_linea = Decimal("0")
    for impuesto in impuestos_linea:
        monto_imp = montos_por_impuesto.get(impuesto.id, Decimal("0"))
        _impuesto_linea_xml(linea_xml, monto_imp, impuesto)
        if acumulador_desglose is not None:
            acumular_desglose_impuesto_linea(acumulador_desglose, impuesto, monto_imp)
        impuesto_neto_linea += monto_imp
    if perfil["incluir_impuesto_asumido_fabrica"]:
        _subelemento_texto(linea_xml, "ImpuestoAsumidoEmisorFabrica", formato_monto_xml_cr(0))
    _subelemento_texto(linea_xml, "ImpuestoNeto", formato_monto_xml_cr(impuesto_neto_linea))
    _subelemento_texto(
        linea_xml,
        "MontoTotalLinea",
        formato_monto_xml_cr(subtotal + impuesto_neto_linea),
    )
    return impuesto_neto_linea
