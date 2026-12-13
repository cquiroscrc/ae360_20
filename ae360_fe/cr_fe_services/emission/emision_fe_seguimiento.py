# -*- coding: utf-8 -*-
"""Emisión FE con seguimiento de pasos para el panel AE360."""

from __future__ import annotations

from typing import Any

from odoo import _

PASOS_EMISION_PLANTILLA: list[dict[str, str]] = [
    {"id": "validar", "label": "Validar documento y compañía"},
    {"id": "xml", "label": "Construir XML del comprobante"},
    {"id": "xsd", "label": "Validar XML (XSD / reglas Hacienda)"},
    {"id": "firmar", "label": "Firmar XML (.p12)"},
    {"id": "hacienda", "label": "Enviar a Hacienda"},
    {"id": "pdf", "label": "Generar PDF de representación"},
]


def plantilla_pasos_vacia() -> list[dict[str, Any]]:
    return [{**paso, "state": "pending", "message": ""} for paso in PASOS_EMISION_PLANTILLA]


def _timestamp_paso(movimiento) -> str:
    if movimiento:
        return movimiento._l10n_cr_fe_log_timestamp_str()
    return ""


def marcar_paso(
    pasos: list[dict[str, Any]],
    paso_id: str,
    estado: str,
    mensaje: str = "",
    *,
    movimiento=None,
) -> None:
    for paso in pasos:
        if paso.get("id") == paso_id:
            paso["state"] = estado
            paso["message"] = (mensaje or "")[:2000]
            paso["at"] = _timestamp_paso(movimiento)
            return


def fallar(
    paso_id: str,
    mensaje: str,
    pasos: list[dict[str, Any]],
    *,
    movimiento=None,
    xml_envio: str = "",
    pdf_base64: str = "",
    consecutivo: str = "",
    clave: str = "",
    estado_final: str = "",
) -> dict[str, Any]:
    etiqueta = next(
        (p.get("label") or paso_id for p in PASOS_EMISION_PLANTILLA if p["id"] == paso_id),
        paso_id,
    )
    marcar_paso(pasos, paso_id, "error", mensaje, movimiento=movimiento)
    return {
        "success": False,
        "mensaje_error": (mensaje or etiqueta)[:2000],
        "pasos": pasos,
        "xml_envio": xml_envio or (movimiento.l10n_cr_fe_xml_envio if movimiento else "") or "",
        "pdf_base64": pdf_base64 or (movimiento.l10n_cr_fe_pdf_factura_electronica if movimiento else "") or "",
        "consecutivo": consecutivo or (movimiento.l10n_cr_fe_consecutivo if movimiento else "") or "",
        "clave": clave or (movimiento.l10n_cr_fe_clave if movimiento else "") or "",
        "estado_final": estado_final or (movimiento.l10n_cr_fe_estado if movimiento else "") or "",
    }


def emitir_factura_electronica_venta_pagada_con_seguimiento(movimiento) -> dict[str, Any]:
    """Emite con pasos y artefactos para el modal del dashboard FE."""
    from .factura_electronica_venta_emitir import _emitir_comprobante_fe

    movimiento.ensure_one()
    pasos = plantilla_pasos_vacia()
    resultado = _emitir_comprobante_fe(movimiento, pasos=pasos)

    if resultado.get("success"):
        origen = (movimiento.env.context.get("l10n_cr_fe_log_origen") or _("Emisión FE")).strip()
        movimiento._l10n_cr_fe_persistir_log_ultimo_envio(resultado, origen=origen)

    return resultado
