# -*- coding: utf-8 -*-
"""Wizard para motivo de rechazo o aceptación parcial (MensajeReceptor)."""

from odoo import fields, models


class FeReceptionRejectWizard(models.TransientModel):
    """
    Wizard para ingresar el motivo de rechazo o aceptación parcial
    antes de enviar el MensajeReceptor a Hacienda.
    """

    _name = "fe.reception.reject.wizard"
    _description = "Motivo de rechazo / aceptación parcial"

    reception_id = fields.Many2one("fe.reception", required=True, readonly=True)
    tipo = fields.Selection(
        [("2", "Aceptación parcial"), ("3", "Rechazo")],
        string="Tipo de respuesta",
        default="3",
        required=True,
    )
    motivo = fields.Text(
        string="Motivo",
        required=True,
        help="Indique el motivo de rechazo o discrepancia en la aceptación parcial.",
    )

    def action_confirmar(self):
        self.ensure_one()
        self.reception_id._enviar_mensaje_receptor(self.tipo, self.motivo)
        return {"type": "ir.actions.act_window_close"}
