# -*- coding: utf-8 -*-
"""
Contexto de validación FE v4.4 (Opción A): callbacks con datos reales de Odoo / catálogos.

Se instala en el hilo actual mediante ``asignar_contexto_validacion_fe_v44`` al ejecutar
``aplicar_todas_validaciones_hacienda_v44``; los módulos de reglas obtienen el contexto con
``obtener_contexto_validacion_fe_v44``.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from lxml.etree import _Element

_var_contexto: ContextVar["ContextoValidacionFeV44 | None"] = ContextVar(
    "ae360_fe_contexto_validacion_v44",
    default=None,
)

# Subset histórico Nota 15 — solo si ``unidad_medida_fe_codigo_valido`` corre sin ``ContextoValidacionFeV44``.
_CODIGOS_UNIDAD_MEDIDA_FE_SIN_CONTEXTO_ODOO: frozenset[str] = frozenset(
    {
        "Al",
        "Alc",
        "cm",
        "cm2",
        "cm3",
        "Col",
        "g",
        "h",
        "kg",
        "km",
        "kWh",
        "l",
        "m",
        "m2",
        "m3",
        "mg",
        "ml",
        "mm",
        "Mes",
        "min",
        "Día",
        "OTR",
        "Semana",
        "Sp",
        "t",
        "Unid",
        "Us",
    }
)

# Nota 12 — solo sin contexto Odoo.
_CODIGOS_TIPO_CODIGO_COMERCIAL_FE_SIN_CONTEXTO_ODOO: frozenset[str] = frozenset({"01", "02", "03", "04", "99"})


@dataclass(frozen=True, slots=True)
class ContextoValidacionFeV44:
    """
    Funciones provistas por Odoo (catálogo local sincronizado desde BCCR, heurísticas CABYS).

    Todas reciben el código CABYS de 13 dígitos (línea principal o surtido) salvo indicación.
    """

    cabys_esta_en_catalogo_local: Callable[[str], bool]
    """True si el código existe en ``l10n_cr.cabys.catalog`` activo (proxy Nota 17 / BCCR)."""
    cabys_requiere_forma_farmaceutica: Callable[[str], bool]
    """True si el CABYS corresponde a medicamento con registro sanitario (Nota 19 / p. 29)."""
    cabys_requiere_detalle_surtido: Callable[[str], bool]
    """True si el CABYS de línea principal exige nodo «DetalleSurtido» (nota 8 / p. 29)."""
    cabys_requiere_numero_vin_serie: Callable[[str], bool]
    """True si el CABYS implica medio de transporte (Nota 6 / p. 28)."""
    cabys_requiere_registro_medicamento: Callable[[str], bool]
    """True si el CABYS implica medicamento con registro (Nota 7 / p. 28)."""
    forma_farmaceutica_codigo_valido: Callable[[str], bool]
    """True si el código de 3 caracteres existe en ``l10n_cr.forma.farmaceutica``."""
    tarifas_iva_xml_nota_8_1_por_codigo: Callable[[str], frozenset[Decimal]]
    """Allowed «Tarifa» / «TarifaSurtido» percentages for a Note 8.1 «CodigoTarifaIVA*» code."""
    tipo_documento_oc_nota_16_valido: Callable[[str], bool]
    """True si el código de 2 caracteres existe en ``l10n_cr.tipo_documento_otros_cargos_fe`` activo."""
    unidad_medida_fe_codigo_valido: Callable[[str], bool]
    """True si el código existe en ``l10n_cr.unidad_medida_fe`` activo (Nota 15)."""
    tipo_codigo_comercial_fe_codigo_valido: Callable[[str], bool]
    """True si el código de 2 dígitos existe en ``l10n_cr.tipo_codigo_comercial_fe`` activo (Nota 12)."""
    codigo_catalogo_fe_valido: Callable[[str, str], bool]
    """True si ``codigo`` existe y está activo en ``l10n_cr.codigo_catalogo_fe`` para ``familia_clave``."""


def asignar_contexto_validacion_fe_v44(
    contexto: ContextoValidacionFeV44,
) -> Token["ContextoValidacionFeV44 | None"]:
    return _var_contexto.set(contexto)


def restablecer_contexto_validacion_fe_v44(token: Token["ContextoValidacionFeV44 | None"]) -> None:
    _var_contexto.reset(token)


def obtener_contexto_validacion_fe_v44() -> ContextoValidacionFeV44:
    contexto = _var_contexto.get()
    if contexto is None:
        raise RuntimeError("ContextoValidacionFeV44 no está activo en este hilo.")
    return contexto


def tarifas_iva_xml_nota_8_1_permitidas_por_codigo(codigo_tarifa: str) -> frozenset[Decimal]:
    """
    Porcentajes «Tarifa» / «TarifaSurtido» admitidos para un código Nota 8.1.

    Con contexto activo: ``account.tax`` (empresa o plantilla) y, si no hay coincidencias, el mapa del anexo.
    Sin contexto (p. ej. pruebas unitarias): solo el mapa del anexo, igual que antes.
    """
    try:
        return obtener_contexto_validacion_fe_v44().tarifas_iva_xml_nota_8_1_por_codigo(codigo_tarifa)
    except RuntimeError:
        from . import catalogos_fe_hacienda_cr as cat_fe

        esperado = cat_fe.porcentaje_tarifa_xml_esperado_nota_8_1(codigo_tarifa)
        if esperado is None:
            return frozenset()
        centavos = Decimal("0.01")
        return frozenset({esperado.quantize(centavos, rounding=ROUND_HALF_UP)})


def tipo_documento_oc_nota_16_valido(codigo: str) -> bool:
    """
    True si «TipoDocumentoOC» es un código Nota 16 admitido.

    Con contexto activo: catálogo Odoo (registro activo). Sin contexto (p. ej. pruebas aisladas):
    valores enumerados en el XSD v4.4.
    """
    c = (codigo or "").strip()
    if len(c) != 2:
        return False
    try:
        return obtener_contexto_validacion_fe_v44().tipo_documento_oc_nota_16_valido(c)
    except RuntimeError:
        from . import catalogos_fe_hacienda_cr as cat_fe

        return c in cat_fe.CODIGOS_TIPO_DOCUMENTO_OC_NOTA_16_FE_CR


def unidad_medida_fe_codigo_valido(codigo: str) -> bool:
    """True si «UnidadMedida*» coincide con un código activo del catálogo Odoo; sin contexto usa un subset fijo local."""
    c = (codigo or "").strip()
    if not c:
        return False
    try:
        return obtener_contexto_validacion_fe_v44().unidad_medida_fe_codigo_valido(c)
    except RuntimeError:
        return c in _CODIGOS_UNIDAD_MEDIDA_FE_SIN_CONTEXTO_ODOO


def tipo_codigo_comercial_fe_codigo_valido(codigo: str) -> bool:
    """True si «Tipo» / «TipoSurtido» coincide con un código activo; sin contexto usa un subset fijo local."""
    c = (codigo or "").strip()
    if len(c) != 2 or not c.isdigit():
        return False
    try:
        return obtener_contexto_validacion_fe_v44().tipo_codigo_comercial_fe_codigo_valido(c)
    except RuntimeError:
        return c in _CODIGOS_TIPO_CODIGO_COMERCIAL_FE_SIN_CONTEXTO_ODOO


def codigo_catalogo_fe_valido(familia_clave: str, codigo: str) -> bool:
    """True si el par familia/código existe en el catálogo Odoo; sin contexto usa mapas del anexo."""
    familia = (familia_clave or "").strip()
    c = (codigo or "").strip()
    if not familia or not c:
        return False
    try:
        return obtener_contexto_validacion_fe_v44().codigo_catalogo_fe_valido(familia, c)
    except RuntimeError:
        from . import catalogos_fe_hacienda_cr as cat_fe

        mapas = {
            "medio_pago": cat_fe.CODIGOS_MEDIO_PAGO_NOTA_11_FE_CR,
            "nota9_codigo_referencia": cat_fe.CODIGOS_REFERENCIA_NOTA_9_FE_CR,
            "nota10_tipo_doc_referencia": cat_fe.CODIGOS_TIPO_DOC_REFERENCIA_NOTA_10_FE_CR,
        }
        return c in mapas.get(familia, frozenset())


def raiz_nc_nd_excluye_validacion_catalogo_cabys_surtido(raiz: _Element) -> bool:
    """
    NC/ND con «InformacionReferencia/Codigo» 08 o 09 (Nota 9): relaja validación catálogo CABYS surtido.

    Anexo p. 29 / Nota 17 (excepción explícita en la tabla).
    """
    from ._base_validacion_hacienda_cr import (
        _hijos_directos_por_nombre,
        _hijos_directos_texto,
        _nombre_local,
    )

    if _nombre_local(raiz) not in ("NotaCreditoElectronica", "NotaDebitoElectronica"):
        return False
    for referencia in _hijos_directos_por_nombre(raiz, "InformacionReferencia"):
        codigo = _hijos_directos_texto(referencia).get("Codigo", "").strip()
        if codigo in ("08", "09"):
            return True
    return False
