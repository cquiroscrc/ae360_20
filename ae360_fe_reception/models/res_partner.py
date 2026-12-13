# -*- coding: utf-8 -*-
from odoo import fields, models


AUTO_RESPONSE_PARTNER_SELECTION = [
    ("inherit", "Heredar de la compañía"),
    ("manual", "Manual"),
    ("accept", "Aceptar"),
    ("accept_partial", "Aceptar parcialmente"),
    ("reject", "Rechazar"),
]


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_ae360_fe_reception_auto_policy = fields.Selection(
        AUTO_RESPONSE_PARTNER_SELECTION,
        string="Política auto-respuesta recepción",
        default="inherit",
    )
    l10n_ae360_fe_reception_auto_max_amount_crc = fields.Float(
        string="Monto máximo CRC auto-respuesta",
        digits=(16, 2),
        help="Si se define, reemplaza el tope automático de la compañía para este proveedor.",
    )
    l10n_ae360_fe_reception_auto_reason = fields.Char(
        string="Motivo auto-respuesta",
        help="Motivo específico para este proveedor cuando la política automática sea aceptar, aceptar parcialmente o rechazar.",
    )
