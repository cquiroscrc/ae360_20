# -*- coding: utf-8 -*-
"""Cierre del XML de comprobantes v4.4 (Otros, orden antes de la firma)."""

from __future__ import annotations

from xml.etree import ElementTree as ET


def _subelemento_texto(padre: ET.Element, nombre: str, texto: str) -> None:
    elemento = ET.SubElement(padre, nombre)
    elemento.text = str(texto).strip()


def agregar_nodo_otros_comprobante(raiz: ET.Element, movimiento) -> None:
    """
    Añade «Otros» antes de la firma digital (XSD v4.4: FE, NC, ND, TE, FEC).

    El nodo es opcional en el esquema, pero documenta la referencia interna Odoo.
    """
    otros = ET.SubElement(raiz, "Otros")
    referencia = (movimiento.ref or movimiento.name or "").strip()
    if referencia:
        _subelemento_texto(otros, "OtroTexto", referencia[:1000])
