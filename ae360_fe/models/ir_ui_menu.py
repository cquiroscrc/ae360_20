# -*- coding: utf-8 -*-
from odoo import _, api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def ae360_fe_reparar_entrada_aplicacion(self):
        """Reasigna la acción de la app AE360 FE al dashboard (y limpia duplicado del instalador)."""
        from odoo.addons.ae360_fe import hooks

        hooks.corregir_menus_raiz_abrian_instalador(self.env)
        hooks.asegurar_xmlids_menu_app_ae360_fe(self.env)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Menú AE360 FE"),
                "message": _(
                    "Se actualizó el enlace del menú. Pulse F5 o recargue la página y vuelva a abrir la app."
                ),
                "type": "success",
                "sticky": False,
            },
        }
