# -*- coding: utf-8 -*-
"""Construcción de XML MensajeReceptor v4.4 (sin firma)."""

from __future__ import annotations

from decimal import Decimal
from xml.etree import ElementTree as ET

from ..utils.decimal_hacienda_cr import formato_monto_xml_cr
from .key_generator import identificacion_sin_separadores

_NS = "https://cdn.comprobanteselectronicos.go.cr/xml-schemas/v4.4/mensajeReceptor"


class XMLBuilder:
    """Genera bytes XML UTF-8 para MensajeReceptor."""

    def build_mensaje_receptor(
        self,
        *,
        clave: str,
        consecutivo_receptor: str,
        fecha_emision_doc: str,
        emisor_cedula: str,
        receptor_cedula: str,
        mensaje: str,
        detalle_mensaje: str,
        monto_total_impuesto: Decimal,
        total_factura: Decimal,
    ) -> bytes:
        """
        ``emisor_cedula`` = cédula del proveedor (vendedor del comprobante original).
        ``receptor_cedula`` = cédula de la compañía que confirma.
        """
        raiz = ET.Element("MensajeReceptor")
        raiz.set("xmlns", _NS)

        def sub(nombre: str, texto: str) -> None:
            el = ET.SubElement(raiz, nombre)
            el.text = texto

        sub("Clave", (clave or "").strip())
        sub("NumeroCedulaEmisor", identificacion_sin_separadores(emisor_cedula))
        sub("FechaEmisionDoc", (fecha_emision_doc or "").strip())
        sub("Mensaje", str(mensaje).strip())
        if str(mensaje).strip() in ("2", "3") or (detalle_mensaje and len(detalle_mensaje.strip()) >= 5):
            sub("DetalleMensaje", (detalle_mensaje or "").strip()[:160])
        sub("MontoTotalImpuesto", formato_monto_xml_cr(monto_total_impuesto))
        sub("TotalFactura", formato_monto_xml_cr(total_factura))
        sub("NumeroCedulaReceptor", identificacion_sin_separadores(receptor_cedula))
        sub("NumeroConsecutivoReceptor", (consecutivo_receptor or "").strip()[:20])

        return (
            b'<?xml version="1.0" encoding="UTF-8"?>\n'
            + ET.tostring(raiz, encoding="utf-8", xml_declaration=False)
        )
