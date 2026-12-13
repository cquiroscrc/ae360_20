# -*- coding: utf-8 -*-
"""Asistente exclusivo: descarga esquemas XSD v4.4 (+ xmldsig) desde fuentes oficiales."""

from odoo import models


class Ae360FeSincronizacionXsdWizard(models.TransientModel):
    _name = "ae360.fe.sincronizacion.xsd.wizard"
    _description = "Sincronizar esquemas XSD v4.4 (Hacienda CR)"

    def action_sincronizar(self):
        self.ensure_one()
        return self.env["ae360.fe.hacienda.sync"].sincronizar_esquemas_xsd_v44()
