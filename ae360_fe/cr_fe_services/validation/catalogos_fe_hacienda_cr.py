# -*- coding: utf-8 -*-
"""
Catálogos de códigos FE Hacienda CR compartidos entre Odoo y validadores XML.

Unidades de medida (Nota 15) y tipo código comercial (Nota 12) viven en Odoo
(``l10n_cr.unidad_medida_fe``, ``l10n_cr.tipo_codigo_comercial_fe``). El respaldo
sin contexto Odoo para validadores puros está en ``contexto_validacion_fe_v44``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

# Nota 20 / XSD «CodigoDescuentoType» — descuentos en línea y en componentes de surtido.
CODIGOS_DESCUENTO_NOTA_20_FE_CR: frozenset[str] = frozenset(f"{indice:02d}" for indice in range(1, 10)) | frozenset(
    {"99"}
)

# Nota 10.1 / XSD «TipoExoneracionType» — «TipoDocumentoEX1» en «Exoneracion» (anexo p. 44–45).
CODIGOS_TIPO_DOCUMENTO_EXONERACION_NOTA_10_1_FE_CR: frozenset[str] = frozenset(
    f"{indice:02d}" for indice in range(1, 12)
) | frozenset({"99"})

# Nota 16 / XSD «TipoDocOtrosCargosType» — «TipoDocumentoOC» en «OtrosCargos».
CODIGOS_TIPO_DOCUMENTO_OC_NOTA_16_FE_CR: frozenset[str] = frozenset(
    f"{indice:02d}" for indice in range(1, 11)
) | frozenset({"99"})

# Anexo / XSD: con códigos 04, 08, 09 o 10 en «TipoDocumentoOC» no es obligatorio «DetalleServicio» si no hay líneas.
CODIGOS_TIPO_DOCUMENTO_OC_OMITEN_DETALLE_SERVICIO_FE_CR: frozenset[str] = frozenset(
    {"04", "08", "09", "10"}
)

# Nota 23 / XSD «NombreInstitucion» en «Exoneracion» (anexo p. 45).
CODIGOS_NOMBRE_INSTITUCION_EXONERACION_NOTA_23_FE_CR: frozenset[str] = frozenset(
    f"{indice:02d}" for indice in range(1, 13)
) | frozenset({"99"})

# Tipo documento exoneración (Nota 10.1) que exigen «Articulo» (anexo p. 45).
CODIGOS_TIPO_EXO_REQUIEREN_ARTICULO_FE_CR: frozenset[str] = frozenset({"02", "03", "06", "07", "08"})

# Tipos de exoneración donde se contrasta «TarifaExonerada» con «Tarifa» del mismo «Impuesto» (anexo p. 46).
CODIGOS_TIPO_EXO_VERIFICAN_TARIFA_EXONERADA_FE_CR: frozenset[str] = frozenset({"04", "11"})

# Nota 8 / XSD «CodigoImpuestoType» — códigos de impuesto en línea y en surtido.
CODIGOS_IMPUESTO_NOTA_8_FE_CR: frozenset[str] = frozenset(
    {"01", "02", "03", "04", "05", "06", "07", "08", "12", "99"}
)

# Nota 8.1 / XSD «CodigoTarifaIVAType» — tarifas IVA cuando el impuesto es 01.
CODIGOS_TARIFA_IVA_NOTA_8_1_FE_CR: frozenset[str] = frozenset(f"{indice:02d}" for indice in range(1, 12))

# Nota 8.1 — porcentaje esperado en «Tarifa» / «TarifaSurtido» (mismo significado que en el XML de Hacienda)
# por cada «CodigoTarifaIVA» / «CodigoTarifaIVASurtido». Debe coincidir con las etiquetas de
# ``account.tax`` (``l10n_cr_codigo_tarifa``) y con la documentación del XSD.
_PORCENTAJE_TARIFA_XML_POR_CODIGO_TARIFA_IVA_NOTA_8_1: dict[str, Decimal] = {
    "01": Decimal("0"),
    "02": Decimal("1"),
    "03": Decimal("2"),
    "04": Decimal("4"),
    "05": Decimal("0"),
    "06": Decimal("4"),
    "07": Decimal("8"),
    "08": Decimal("13"),
    "09": Decimal("0.5"),
    "10": Decimal("0"),
    "11": Decimal("0"),
}

_CENTAVOS_TARIFA_IVA = Decimal("0.01")


def porcentaje_tarifa_xml_esperado_nota_8_1(codigo_tarifa: str) -> Decimal | None:
    """Expected «Tarifa» percentage for a Note 8.1 tariff code, or None if unknown."""
    c = (codigo_tarifa or "").strip()
    if not c:
        return None
    return _PORCENTAJE_TARIFA_XML_POR_CODIGO_TARIFA_IVA_NOTA_8_1.get(c)


def tarifa_xml_coherente_con_codigo_tarifa_iva_nota_8_1(codigo_tarifa: str, tarifa: Decimal) -> bool:
    """True if «Tarifa» matches the official percentage for «CodigoTarifaIVA» (Note 8.1)."""
    esperado = porcentaje_tarifa_xml_esperado_nota_8_1(codigo_tarifa)
    if esperado is None:
        return True
    q = _CENTAVOS_TARIFA_IVA
    return tarifa.quantize(q, rounding=ROUND_HALF_UP) == esperado.quantize(q, rounding=ROUND_HALF_UP)


def codigo_tarifa_iva_nota_8_1_desde_porcentaje(porcentaje: Decimal) -> str | None:
    """Map an IVA percentage to the official «CodigoTarifaIVA» (Note 8.1), if known."""
    q = _CENTAVOS_TARIFA_IVA
    pct = abs(porcentaje).quantize(q, rounding=ROUND_HALF_UP)
    for codigo, esperado in _PORCENTAJE_TARIFA_XML_POR_CODIGO_TARIFA_IVA_NOTA_8_1.items():
        if esperado.quantize(q, rounding=ROUND_HALF_UP) == pct:
            return codigo
    return None


# Nota 21 — IVA cobrado a nivel de fábrica (campo «IVACobradoFabrica*»).
CODIGOS_IVA_COBRADO_FABRICA_NOTA_21_FE_CR: frozenset[str] = frozenset({"01", "02"})


# Nota 22 — Tipo de transacción (campo «TipoTransaccion» en línea de detalle, anexo v4.4).
CODIGOS_TIPO_TRANSACCION_NOTA_22: frozenset[str] = frozenset(f"{indice:02d}" for indice in range(1, 14))

# Nota 11 — «TipoMedioPago» en «ResumenFactura/MedioPago».
CODIGOS_MEDIO_PAGO_NOTA_11_FE_CR: frozenset[str] = frozenset(
    f"{indice:02d}" for indice in range(1, 8)
) | frozenset({"99"})

# Nota 9 — «InformacionReferencia/Codigo».
CODIGOS_REFERENCIA_NOTA_9_FE_CR: frozenset[str] = frozenset(
    f"{indice:02d}" for indice in (1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17)
) | frozenset({"99"})

# Nota 10 — «InformacionReferencia/TipoDocIR».
CODIGOS_TIPO_DOC_REFERENCIA_NOTA_10_FE_CR: frozenset[str] = frozenset(
    f"{indice:02d}" for indice in range(1, 21)
) | frozenset({"99"})
