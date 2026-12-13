# -*- coding: utf-8 -*-
"""PDF de representación gráfica FE Costa Rica (español, consecutivo Hacienda, clave y QR)."""

from odoo import api, models


class ReportFacturaElectronicaCr(models.AbstractModel):
    _name = "report.ae360_fe.report_factura_electronica_cr"
    _description = "Factura electrónica CR — representación gráfica"

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env["account.move"].browse(docids)
        lang = self.env.context.get("lang")
        if not lang and docs:
            lang = docs[:1]._l10n_cr_fe_idioma_pdf_representacion()
        return {
            "doc_ids": docids,
            "doc_model": "account.move",
            "docs": docs,
            "lang": lang or "es_CR",
        }
