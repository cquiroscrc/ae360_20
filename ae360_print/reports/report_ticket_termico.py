# -*- coding: utf-8 -*-

from odoo import api, models


class ReportTicketTermico(models.AbstractModel):
    _name = "report.ae360_print.report_ticket_termico"
    _description = "Ticket térmico / documento (QWeb-PDF; datos vía account.move._ae360_datos_ticket_layout)"

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env["account.move"].browse(docids)
        return {
            "docs": docs,
        }
