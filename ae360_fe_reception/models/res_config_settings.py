# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    l10n_ae360_fe_reception_auto_enabled = fields.Boolean(
        related="company_id.l10n_ae360_fe_reception_auto_enabled",
        readonly=False,
        string="Respuesta automática de recepción",
    )
    l10n_ae360_fe_reception_auto_default_policy = fields.Selection(
        related="company_id.l10n_ae360_fe_reception_auto_default_policy",
        readonly=False,
        string="Política automática por defecto",
    )
    l10n_ae360_fe_reception_auto_only_mapped_partner = fields.Boolean(
        related="company_id.l10n_ae360_fe_reception_auto_only_mapped_partner",
        readonly=False,
        string="Solo proveedores mapeados",
    )
    l10n_ae360_fe_reception_auto_max_amount_crc = fields.Float(
        related="company_id.l10n_ae360_fe_reception_auto_max_amount_crc",
        readonly=False,
        string="Monto máximo CRC",
    )
    l10n_ae360_fe_reception_auto_reason_accept = fields.Char(
        related="company_id.l10n_ae360_fe_reception_auto_reason_accept",
        readonly=False,
        string="Motivo aceptación",
    )
    l10n_ae360_fe_reception_auto_reason_partial = fields.Char(
        related="company_id.l10n_ae360_fe_reception_auto_reason_partial",
        readonly=False,
        string="Motivo aceptación parcial",
    )
    l10n_ae360_fe_reception_auto_reason_reject = fields.Char(
        related="company_id.l10n_ae360_fe_reception_auto_reason_reject",
        readonly=False,
        string="Motivo rechazo",
    )
