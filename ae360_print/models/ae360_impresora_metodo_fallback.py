# -*- coding: utf-8 -*-

from odoo import fields, models


class AE360MetodoFallback(models.Model):
    _name = "ae360.impresora.metodo_fallback"
    _description = "Métodos de fallback para impresión"
    _order = "id"

    name = fields.Char(
        string="Método",
        readonly=True,
    )
    code = fields.Char(
        string="Código",
        readonly=True,
    )

    _sql_constraints = [
        (
            "ae360_metodo_fallback_unico",
            "unique(code)",
            "El código del método debe ser único.",
        ),
    ]