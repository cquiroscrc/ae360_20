# -*- coding: utf-8 -*-
from odoo import fields, models


AUTO_RESPONSE_COMPANY_SELECTION = [
    ("manual", "Manual"),
    ("accept", "Aceptar"),
    ("accept_partial", "Aceptar parcialmente"),
    ("reject", "Rechazar"),
]


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_ae360_fe_reception_auto_enabled = fields.Boolean(
        string="Respuesta automática de recepción",
        default=False,
        help="Si está activo, Odoo puede aceptar o rechazar automáticamente comprobantes recibidos según la política configurada.",
    )
    l10n_ae360_fe_reception_auto_default_policy = fields.Selection(
        AUTO_RESPONSE_COMPANY_SELECTION,
        string="Política automática por defecto",
        default="manual",
    )
    l10n_ae360_fe_reception_auto_only_mapped_partner = fields.Boolean(
        string="Solo proveedores mapeados",
        default=True,
        help="Si está activo, solo se aplicará la auto-respuesta cuando el emisor ya exista como proveedor en Odoo.",
    )
    l10n_ae360_fe_reception_auto_max_amount_crc = fields.Float(
        string="Monto máximo CRC",
        digits=(16, 2),
        help="Tope en colones para aplicar la auto-respuesta. Si el comprobante viene en otra moneda se usa el equivalente en CRC según el tipo de cambio del XML. Deje 0 para no limitar por monto.",
    )
    l10n_ae360_fe_reception_auto_reason_accept = fields.Char(
        string="Motivo automático de aceptación",
        default="Comprobante aceptado automáticamente según política configurada.",
    )
    l10n_ae360_fe_reception_auto_reason_partial = fields.Char(
        string="Motivo automático de aceptación parcial",
        default="Aceptación parcial automática según política configurada.",
    )
    l10n_ae360_fe_reception_auto_reason_reject = fields.Char(
        string="Motivo automático de rechazo",
        default="Comprobante rechazado automáticamente según política configurada.",
    )
