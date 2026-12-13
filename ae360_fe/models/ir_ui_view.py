# -*- coding: utf-8 -*-
from odoo import models


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    def ae360_fe_reparar_vistas_lista_cabys(self):
        from odoo.addons.ae360_fe import hooks

        hooks.asegurar_vistas_lista_cabys(self.env)
        return True
