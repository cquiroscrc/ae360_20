# -*- coding: utf-8 -*-

from odoo import fields, models


class AE360ImpresoraLogPrueba(models.Model):
    _name = "ae360.impresora.log_prueba"
    _description = "Log de pruebas de conexión de impresoras AE360"
    _order = "fecha desc"

    impresora_id = fields.Many2one(
        "ae360.impresora",
        string="Impresora",
        required=True,
        ondelete="cascade",
    )
    fecha = fields.Datetime(
        string="Fecha",
        required=True,
        default=lambda self: fields.Datetime.now(),
    )
    exitoso = fields.Boolean(
        string="Exitoso",
    )
    mensaje = fields.Text(
        string="Resultado",
    )