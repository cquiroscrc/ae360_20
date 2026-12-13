# -*- coding: utf-8 -*-
"""Asistente: sincroniza correspondencia CIIU3/CIIU4 desde PDF Hacienda."""

from odoo import fields, models

from ..models.l10n_cr_ciiu_correspondencia import URL_CIIU_HACIENDA_DEFECTO


class Ae360FeSincronizacionCiiuWizard(models.TransientModel):
    _name = "ae360.fe.sincronizacion.ciiu.wizard"
    _description = "Sincronizar correspondencia CIIU Hacienda"

    url_pdf = fields.Char(
        string="URL del PDF",
        default=URL_CIIU_HACIENDA_DEFECTO,
        required=True,
        help="Documento oficial: CorrespondenciaATVCIIU3-TRIBUCRCIIU4-Completo.pdf",
    )

    def action_sincronizar(self):
        self.ensure_one()
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ae360_fe.ciiu_correspondencia_url", (self.url_pdf or "").strip())
        return self.env["ae360.fe.hacienda.sync"].sincronizar_correspondencia_ciiu_hacienda()
