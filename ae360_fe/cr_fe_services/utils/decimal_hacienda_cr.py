# -*- coding: utf-8 -*-
"""Redondeo y texto XML para montos según Hacienda CR (FE v4.4, DecimalDineroType).

- Punto como separador decimal; sin separador de miles (``format(..., "f")``).
- Cinco decimales máximo: ``quantize`` con ``ROUND_HALF_UP`` (primer dígito descartado ≥ 5
  incrementa el último conservado), no el ``ROUND_HALF_EVEN`` por defecto de ``Decimal``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

exponente_redondeo_dinero = Decimal("0.00001")


def formato_monto_xml_cr(valor: Decimal | str) -> str:
    """Serializa un monto para nodos ``xs:decimal`` / DecimalDineroType en XML v4.4."""
    numerico = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    redondeado = numerico.quantize(exponente_redondeo_dinero, rounding=ROUND_HALF_UP)
    texto = format(redondeado, "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto or "0"
