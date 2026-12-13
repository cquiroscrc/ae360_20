# -*- coding: utf-8 -*-
"""Integración con el asistente de envío de facturas (mismo PDF que el correo)."""

import base64
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class AccountMoveSend(models.AbstractModel):
    _inherit = "account.move.send"

    def _ae360_replace_partner_name_for_display(self, move, value):
        """Reemplaza nombre del partner por el nombre visible del comprobante."""
        if not value:
            return value
        partner_name = (move.partner_id.name or "").strip()
        display_name = ""
        if "ae360_partner_display_name" in move._fields:
            display_name = (move.ae360_partner_display_name or "").strip()
        if not partner_name or not display_name or partner_name == display_name:
            return value
        return value.replace(partner_name, display_name)

    @api.model
    def _hook_invoice_document_after_pdf_report_render(self, invoice, invoice_data):
        super()._hook_invoice_document_after_pdf_report_render(invoice, invoice_data)
        if invoice.move_type not in ("out_invoice", "out_refund"):
            return
        adjunto_pdf = invoice_data.get("pdf_attachment_values") or {}
        bytes_pdf = adjunto_pdf.get("raw")
        if not bytes_pdf:
            return
        clave = (invoice.l10n_cr_fe_clave or "").strip()
        if len(clave) == 50:
            adjunto_pdf["name"] = f"{clave}.pdf"
            invoice_data["pdf_attachment_values"] = adjunto_pdf
        try:
            invoice.l10n_cr_fe_guardar_pdf_representacion(bytes_pdf)
        except Exception:  # noqa: BLE001
            _logger.exception(
                "ae360_fe: no se pudo copiar el PDF de correo a campos FE (move %s)", invoice.id
            )

    @api.model
    def _get_invoice_extra_attachments(self, move):
        attachments = super()._get_invoice_extra_attachments(move)
        if move.move_type not in ("out_invoice", "out_refund"):
            return attachments
        xml_texto = (move.l10n_cr_fe_xml_envio or "").strip()
        if not xml_texto:
            return attachments
        nombre = move.l10n_cr_fe_nombre_archivo_hacienda("xml") or "comprobante.xml"
        existente = attachments.filtered(
            lambda a: a.res_model == "account.move"
            and a.res_id == move.id
            and a.name == nombre
        )
        if existente:
            return attachments | existente
        adjunto = (
            self.env["ir.attachment"]
            .sudo()
            .create(
                {
                    "name": nombre,
                    "type": "binary",
                    "datas": base64.b64encode(xml_texto.encode("utf-8")),
                    "res_model": "account.move",
                    "res_id": move.id,
                    "mimetype": "application/xml",
                }
            )
        )
        return attachments | adjunto

    @api.model
    def _get_default_mail_subject(self, move, mail_template, mail_lang):
        subject = super()._get_default_mail_subject(move, mail_template, mail_lang)
        return self._ae360_replace_partner_name_for_display(move, subject)

    @api.model
    def _get_default_mail_body(self, move, mail_template, mail_lang):
        body = super()._get_default_mail_body(move, mail_template, mail_lang)
        return self._ae360_replace_partner_name_for_display(move, body)
