# -*- coding: utf-8 -*-

from odoo import api, models


class ReportEtiquetaZpl(models.AbstractModel):
    _name = "report.ae360_print.report_etiqueta_zpl"
    _description = "Etiqueta ZPL para impresión desde navegador"

    @api.model
    def _get_report_values(self, docids, data=None):
        if self.env.context.get("active_model") == "product.template":
            docs = self.env["product.template"].browse(docids)
            tipo = "template"
        else:
            docs = self.env["product.product"].browse(docids)
            tipo = "product"

        return {
            "docs": docs,
            "tipo": tipo,
        }