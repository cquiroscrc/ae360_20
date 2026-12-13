# -*- coding: utf-8 -*-
from odoo import _, models


class RepararVistasCabysWizard(models.TransientModel):
    _name = "ae360_fe.reparar_vistas_cabys_wizard"
    _description = "Asistente para reparar vistas lista CABYS"

    def accion_ejecutar_reparacion(self):
        self.env["ir.ui.view"].ae360_fe_reparar_vistas_lista_cabys()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Vistas CABYS"),
                "message": _("Se aplicó la reparación de vistas lista CABYS."),
                "type": "success",
                "sticky": False,
            },
            "next": {"type": "ir.actions.act_window_close"},
        }
