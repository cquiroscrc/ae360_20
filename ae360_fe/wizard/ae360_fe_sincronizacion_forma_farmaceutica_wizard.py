# -*- coding: utf-8 -*-
"""Asistente exclusivo: sincroniza el catálogo de formas farmacéuticas (Nota 9 Hacienda)."""

from odoo import models


class Ae360FeSincronizacionFormaFarmaceuticaWizard(models.TransientModel):
    _name = "ae360.fe.sincronizacion.forma.farmaceutica.wizard"
    _description = "Sincronizar formas farmacéuticas desde Hacienda"

    def action_sincronizar(self):
        self.ensure_one()
        return self.env["ae360.fe.hacienda.sync"].sincronizar_formas_farmaceuticas_hacienda()
