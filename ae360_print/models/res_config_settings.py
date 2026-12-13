# -*- coding: utf-8 -*-

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    ae360_nombre_comercial_ticket = fields.Char(
        related="company_id.ae360_nombre_comercial_ticket",
        readonly=False,
    )
    ae360_ticket_texto_legal = fields.Text(
        related="company_id.ae360_ticket_texto_legal",
        readonly=False,
    )
    ae360_ticket_razon_social = fields.Char(
        related="company_id.ae360_ticket_razon_social",
        readonly=False,
    )
    ae360_ticket_ancho_papel = fields.Selection(
        related="company_id.ae360_ticket_ancho_papel",
        readonly=False,
    )
    ae360_etiqueta_simbologia = fields.Selection(
        related="company_id.ae360_etiqueta_simbologia",
        readonly=False,
    )
    ae360_etiqueta_dato_origen = fields.Selection(
        related="company_id.ae360_etiqueta_dato_origen",
        readonly=False,
    )
    ae360_etiqueta_ancho_mm = fields.Float(
        related="company_id.ae360_etiqueta_ancho_mm",
        readonly=False,
    )
    ae360_etiqueta_alto_mm = fields.Float(
        related="company_id.ae360_etiqueta_alto_mm",
        readonly=False,
    )
    ae360_etiqueta_dpi = fields.Selection(
        related="company_id.ae360_etiqueta_dpi",
        readonly=False,
    )
    ae360_etiqueta_alto_barcode_dots = fields.Integer(
        related="company_id.ae360_etiqueta_alto_barcode_dots",
        readonly=False,
    )

    ae360_print_ws_port = fields.Integer(
        related="company_id.ae360_print_ws_port",
        readonly=False,
    )
    ae360_print_polling_interval = fields.Integer(
        related="company_id.ae360_print_polling_interval",
        readonly=False,
    )
    ae360_print_auto_register = fields.Boolean(
        related="company_id.ae360_print_auto_register",
        readonly=False,
    )
    ae360_print_job_retention_days = fields.Integer(
        related="company_id.ae360_print_job_retention_days",
        readonly=False,
    )

    def action_ae360_abrir_impresoras(self):
        return self.env["ir.actions.act_window"]._for_xml_id("ae360_print.action_ae360_impresora")

    def action_ae360_abrir_print_clients(self):
        return self.env["ir.actions.act_window"]._for_xml_id("ae360_print.action_ae360_print_client")

    def action_ae360_abrir_compilacion_cliente(self):
        return {
            "type": "ir.actions.act_url",
            "url": "/ae360_print/client/pagina_compilacion",
            "target": "new",
        }
