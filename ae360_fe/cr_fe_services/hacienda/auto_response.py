# -*- coding: utf-8 -*-
"""Reglas puras para auto-respuesta de recepción FE (sin dependencia de Odoo)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class DecisionAutoRespuesta:
    """Resultado de evaluar_respuesta_automatica."""

    apply: bool
    tipo_hacienda: str
    motivo: str
    policy: str


def evaluar_respuesta_automatica(
    *,
    enabled: bool,
    state: str,
    has_xml: bool,
    mapped_partner: bool,
    only_mapped_partner: bool,
    company_policy: str,
    partner_policy: str,
    total_amount_crc: float,
    company_max_amount_crc: float,
    partner_max_amount_crc: float,
    company_reason_accept: str,
    company_reason_partial: str,
    company_reason_reject: str,
    partner_reason: str,
) -> DecisionAutoRespuesta:
    """
    Decide si se debe enviar un MensajeReceptor automático.

    ``tipo_hacienda``: "1" aceptación, "2" parcial, "3" rechazo (vacío si no aplica).
    """
    manual = DecisionAutoRespuesta(False, "", "", "manual")
    if not enabled:
        return manual

    politica_efectiva = company_policy or "manual"
    if partner_policy and partner_policy != "inherit":
        politica_efectiva = partner_policy

    if politica_efectiva == "manual":
        return manual

    if state not in ("nuevo", "borrador"):
        return manual

    if not has_xml:
        return manual

    if only_mapped_partner and not mapped_partner:
        return manual

    tope = 0.0
    if partner_max_amount_crc and partner_max_amount_crc > 0:
        tope = float(partner_max_amount_crc)
    elif company_max_amount_crc and company_max_amount_crc > 0:
        tope = float(company_max_amount_crc)

    if tope > 0 and float(total_amount_crc or 0.0) > tope:
        return manual

    mapa_tipo = {
        "accept": "1",
        "accept_partial": "2",
        "reject": "3",
    }
    tipo_hacienda = mapa_tipo.get(politica_efectiva, "")
    if not tipo_hacienda:
        return manual

    if partner_policy and partner_policy != "inherit" and (partner_reason or "").strip():
        motivo = partner_reason.strip()
    elif politica_efectiva == "accept":
        motivo = (company_reason_accept or "Comprobante aceptado automáticamente.").strip()
    elif politica_efectiva == "accept_partial":
        motivo = (company_reason_partial or "Aceptación parcial automática.").strip()
    else:
        motivo = (company_reason_reject or "Rechazo automático.").strip()

    if politica_efectiva in ("accept_partial", "reject") and len(motivo) < 5:
        motivo = "Motivo automático según política configurada."

    return DecisionAutoRespuesta(
        apply=True,
        tipo_hacienda=tipo_hacienda,
        motivo=motivo[:160],
        policy=politica_efectiva,
    )
