# -*- coding: utf-8 -*-
"""Fixtures and stubs for Hacienda v4.4 validation unit tests."""

from __future__ import annotations

from decimal import Decimal
from lxml import etree

from odoo.addons.ae360_fe.cr_fe_services.validation.contexto_validacion_fe_v44 import (
    ContextoValidacionFeV44,
)


def xml_desde_fragmento(raiz_local: str, cuerpo: str) -> etree._Element:
    """Parse a minimal document with the given root local name."""
    xml = f'<?xml version="1.0" encoding="UTF-8"?><{raiz_local} xmlns="https://cdn.comprobanteselectronicos.go.cr/xml-schemas/v4.4/{raiz_local}">{cuerpo}</{raiz_local}>'
    return etree.fromstring(xml.encode("utf-8"))


def receptor_minimo(nombre: str = "Cliente Prueba SA", tipo: str = "02", numero: str = "3101234567") -> str:
    return (
        f"<Receptor><Nombre>{nombre}</Nombre>"
        f"<Identificacion><Tipo>{tipo}</Tipo><Numero>{numero}</Numero></Identificacion>"
        f"</Receptor>"
    )


def construir_contexto_stub() -> ContextoValidacionFeV44:
    """Context with permissive catalog callbacks for isolated XML tests."""

    def _siempre_cabys(_codigo: str) -> bool:
        return True

    def _nunca_heuristica(_codigo: str) -> bool:
        return False

    def _tarifas(codigo_tarifa: str) -> frozenset[Decimal]:
        from odoo.addons.ae360_fe.cr_fe_services.validation import catalogos_fe_hacienda_cr as cat_fe

        esperado = cat_fe.porcentaje_tarifa_xml_esperado_nota_8_1(codigo_tarifa)
        return frozenset({esperado}) if esperado is not None else frozenset()

    def _codigo_catalogo(_familia: str, _codigo: str) -> bool:
        return True

    return ContextoValidacionFeV44(
        cabys_esta_en_catalogo_local=_siempre_cabys,
        cabys_requiere_forma_farmaceutica=_nunca_heuristica,
        cabys_requiere_detalle_surtido=_nunca_heuristica,
        cabys_requiere_numero_vin_serie=_nunca_heuristica,
        cabys_requiere_registro_medicamento=_nunca_heuristica,
        forma_farmaceutica_codigo_valido=lambda c: len((c or "").strip()) == 3,
        tarifas_iva_xml_nota_8_1_por_codigo=_tarifas,
        tipo_documento_oc_nota_16_valido=lambda c: len((c or "").strip()) == 2,
        unidad_medida_fe_codigo_valido=lambda c: bool((c or "").strip()),
        tipo_codigo_comercial_fe_codigo_valido=lambda c: len((c or "").strip()) == 2,
        codigo_catalogo_fe_valido=_codigo_catalogo,
    )
