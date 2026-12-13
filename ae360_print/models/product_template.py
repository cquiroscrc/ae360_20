# -*- coding: utf-8 -*-

from odoo import models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def action_ae360_imprimir_etiqueta_colilla(self):
        """Abre el modal de impresión para etiquetas (ZPL)."""
        self.ensure_one()
        accion = self.env["ir.actions.act_window"]._for_xml_id(
            "ae360_print.action_ae360_impresion_wizard"
        )
        accion["context"] = {
            "default_proposito": "etiquetas",
            "default_product_template_id": self.id,
        }
        return accion
