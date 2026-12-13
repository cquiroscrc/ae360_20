# -*- coding: utf-8 -*-
"""Parser tolerante de comprobantes electrónicos CR v4.4 (namespaces variables)."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any
from xml.etree import ElementTree as ET


def _buscar_primer_texto(raiz: ET.Element, nombre_local: str) -> str:
    for el in raiz.iter():
        tag = el.tag.split("}")[-1] if el.tag else ""
        if tag == nombre_local and el.text and el.text.strip():
            return el.text.strip()
    return ""


def _buscar_emisor_receptor(raiz: ET.Element, rol: str) -> dict[str, str]:
    """Encuentra el primer nodo Emisor o Receptor y devuelve nombre, tipo y número."""
    resultado = {"nombre": "", "tipo": "", "numero": ""}
    contenedor: ET.Element | None = None
    for el in raiz.iter():
        tag = el.tag.split("}")[-1] if el.tag else ""
        if tag == rol:
            contenedor = el
            break
    if contenedor is None:
        return resultado
    for el in contenedor.iter():
        tag = el.tag.split("}")[-1] if el.tag else ""
        if tag == "Nombre" and el.text and not resultado["nombre"]:
            resultado["nombre"] = el.text.strip()
        if tag == "Identificacion":
            for hijo in el:
                ht = hijo.tag.split("}")[-1] if hijo.tag else ""
                if ht == "Tipo" and hijo.text:
                    resultado["tipo"] = hijo.text.strip()
                if ht == "Numero" and hijo.text:
                    resultado["numero"] = hijo.text.strip()
    return resultado


def _lineas_detalle(raiz: ET.Element) -> list[dict[str, Any]]:
    lineas: list[dict[str, Any]] = []
    for linea in raiz.iter():
        tag = linea.tag.split("}")[-1] if linea.tag else ""
        if tag != "LineaDetalle":
            continue
        datos: dict[str, Any] = {"descripcion": "", "cantidad": "1", "precio": "0"}
        for el in linea.iter():
            t = el.tag.split("}")[-1] if el.tag else ""
            if t == "Cantidad" and el.text:
                datos["cantidad"] = el.text.strip()
            elif t in ("Detalle", "CodigoComercial") and el.text and not datos["descripcion"]:
                if t == "Detalle":
                    datos["descripcion"] = el.text.strip()
            elif t == "PrecioUnitario" and el.text:
                datos["precio"] = el.text.strip()
        for el in linea.iter():
            t = el.tag.split("}")[-1] if el.tag else ""
            if t == "Detalle" and el.text:
                datos["descripcion"] = el.text.strip()
                break
        lineas.append(datos)
    return lineas


class DocumentoParseado:
    """Resultado de ``XMLParser.parsear``."""

    def __init__(self) -> None:
        self.errores_parse: list[str] = []
        self.clave: str = ""
        self.consecutivo: str = ""
        self.tipo_comprobante: str = ""
        self.fecha_emision: str = ""
        self.emisor_nombre: str = ""
        self.emisor_cedula_tipo: str = ""
        self.emisor_cedula_numero: str = ""
        self.emisor_correo: str = ""
        self.receptor_cedula_numero: str = ""
        self.receptor_actividad: str = ""
        self.total_impuesto: str = "0"
        self.total_comprobante: str = "0"
        self.codigo_moneda: str = "CRC"
        self.tipo_cambio: str = "1"
        self.lineas: list[dict[str, Any]] = []


class XMLParser:
    """Extrae datos mínimos del XML para recepción y factura de proveedor."""

    def parsear(self, xml_bytes: bytes) -> DocumentoParseado:
        doc = DocumentoParseado()
        if not xml_bytes or not xml_bytes.strip():
            doc.errores_parse.append("XML vacío.")
            return doc
        try:
            raiz = ET.fromstring(xml_bytes)
        except ET.ParseError as exc:
            doc.errores_parse.append(f"XML inválido: {exc}")
            return doc

        doc.clave = _buscar_primer_texto(raiz, "Clave")
        doc.consecutivo = _buscar_primer_texto(raiz, "NumeroConsecutivo")
        if not doc.tipo_comprobante:
            cod = _buscar_primer_texto(raiz, "CodigoTipoComprobante") or _buscar_primer_texto(
                raiz, "TipoComprobante"
            )
            if cod:
                solo = re.sub(r"[^0-9]", "", cod)
                doc.tipo_comprobante = solo.zfill(2)[-2:] if solo else ""
        doc.fecha_emision = _buscar_primer_texto(raiz, "FechaEmision")

        em = _buscar_emisor_receptor(raiz, "Emisor")
        doc.emisor_nombre = em["nombre"]
        doc.emisor_cedula_tipo = em["tipo"]
        doc.emisor_cedula_numero = em["numero"]

        re = _buscar_emisor_receptor(raiz, "Receptor")
        doc.receptor_cedula_numero = re["numero"]
        doc.receptor_actividad = _buscar_primer_texto(raiz, "CodigoActividadReceptor") or _buscar_primer_texto(
            raiz, "CodigoActividad"
        )

        doc.emisor_correo = _buscar_primer_texto(raiz, "CorreoEmisor") or _buscar_primer_texto(
            raiz, "Correo"
        )

        doc.codigo_moneda = _buscar_primer_texto(raiz, "CodigoMoneda") or "CRC"
        doc.tipo_cambio = _buscar_primer_texto(raiz, "TipoCambio") or "1"

        for el in raiz.iter():
            tag = el.tag.split("}")[-1] if el.tag else ""
            if tag != "ResumenFactura":
                continue
            for hijo in el.iter():
                ht = hijo.tag.split("}")[-1] if hijo.tag else ""
                if ht == "TotalImpuesto" and hijo.text:
                    doc.total_impuesto = hijo.text.strip()
                if ht == "TotalComprobante" and hijo.text:
                    doc.total_comprobante = hijo.text.strip()
            break

        if not doc.total_comprobante or doc.total_comprobante == "0":
            total_venta = _buscar_primer_texto(raiz, "TotalVenta")
            if total_venta:
                doc.total_comprobante = total_venta

        doc.lineas = _lineas_detalle(raiz)

        if doc.clave and len(doc.clave) == 50 and doc.clave.isalnum():
            try:
                from .key_generator import KeyGenerator

                doc.consecutivo = doc.consecutivo or KeyGenerator.describir_clave(doc.clave)["consecutivo"]
                if not doc.tipo_comprobante:
                    doc.tipo_comprobante = KeyGenerator.describir_consecutivo(doc.consecutivo)["tipo"]
            except Exception:
                pass

        if not doc.clave or len(doc.clave) != 50:
            doc.errores_parse.append("No se encontró Clave válida de 50 caracteres.")
        return doc
