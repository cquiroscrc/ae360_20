# -*- coding: utf-8 -*-
"""Envío de correo con PDF/XML FE y control de ritmo (anti-bloqueo SMTP)."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

_logger = logging.getLogger(__name__)

_PATRONES_BLOQUEO_CORREO = re.compile(
    r"421|450|451|452|454|550|552|553|554|rate.?limit|too many|throttl|"
    r"temporar|blocked|block list|greylist|spam|4\.7\.|5\.7\.|connection refused",
    re.IGNORECASE,
)


def es_error_bloqueo_correo(mensaje: str) -> bool:
    """Indica si el fallo parece límite del servidor de correo (reintentar más tarde)."""
    return bool(_PATRONES_BLOQUEO_CORREO.search(mensaje or ""))


def enviar_correo_comprobante_fe(movimiento) -> dict[str, Any]:
    """Envía la factura por correo (PDF + XML FE). Devuelve estado y mensaje."""
    movimiento.ensure_one()
    compania = movimiento.company_id.sudo()
    partner = movimiento.partner_id.commercial_partner_id
    email = (partner.email or "").strip()
    if not email:
        return {"ok": False, "estado": "sin_correo", "mensaje": "El cliente no tiene correo electrónico."}
    if not compania.l10n_cr_fe_correo_auto_tras_emision and not movimiento.env.context.get(
        "l10n_cr_fe_correo_manual"
    ):
        return {
            "ok": False,
            "estado": "omitido",
            "mensaje": "Envío automático de correo desactivado en la compañía.",
        }
    if movimiento.l10n_cr_fe_estado == "rechazado":
        return {
            "ok": False,
            "estado": "omitido",
            "mensaje": "No se envía correo: el comprobante fue rechazado por Hacienda.",
        }
    if not (movimiento.l10n_cr_fe_xml_respuesta or "").strip():
        return {
            "ok": False,
            "estado": "pendiente",
            "mensaje": "Pendiente: aún no existe respuesta de Hacienda para respaldar el envío al cliente.",
        }
    if movimiento.l10n_cr_fe_estado != "aceptado":
        return {
            "ok": False,
            "estado": "pendiente",
            "mensaje": (
                "Pendiente: el comprobante todavía no tiene estado final aceptado "
                "(actual: %s)." % (movimiento.l10n_cr_fe_estado or "sin_estado")
            ),
        }
    intervalo = max(10, int(compania.l10n_cr_fe_correo_intervalo_seg or 45))
    icp = movimiento.env["ir.config_parameter"].sudo()
    clave_ultimo = f"ae360_fe.correo_ultimo_envio_ts_{compania.id}"
    ultimo = float(icp.get_param(clave_ultimo, "0") or 0)
    ahora = time.time()
    if ultimo and (ahora - ultimo) < intervalo:
        espera = int(intervalo - (ahora - ultimo)) + 1
        return {
            "ok": False,
            "estado": "espera",
            "mensaje": f"Esperando intervalo entre correos ({espera}s restantes).",
        }
    try:
        envio = movimiento.env["account.move.send"].with_context(
            allow_partners_without_mail=False,
        )
        envio._generate_and_send_invoices(
            movimiento,
            from_cron=True,
            allow_raising=True,
            allow_fallback_pdf=True,
            sending_methods={"email"},
        )
        icp.set_param(clave_ultimo, str(ahora))
        return {"ok": True, "estado": "enviado", "mensaje": f"Correo enviado a {email}."}
    except Exception as exc:  # noqa: BLE001
        texto = str(exc)
        _logger.warning(
            "ae360_fe: error enviando correo FE (move %s): %s",
            movimiento.id,
            texto,
            exc_info=True,
        )
        if es_error_bloqueo_correo(texto):
            return {
                "ok": False,
                "estado": "espera",
                "mensaje": f"Bloqueo o límite del servidor de correo: {texto[:500]}",
            }
        return {"ok": False, "estado": "error", "mensaje": texto[:1000]}
