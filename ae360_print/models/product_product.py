# -*- coding: utf-8 -*-

from odoo import models


class ProductProduct(models.Model):
    _inherit = "product.product"

    def action_ae360_imprimir_etiqueta_variante(self):
        """Abre el modal de impresión para la variante de producto (ZPL)."""
        self.ensure_one()
        accion = self.env["ir.actions.act_window"]._for_xml_id(
            "ae360_print.action_ae360_impresion_wizard"
        )
        accion["context"] = {
            "default_proposito": "etiquetas",
            "default_product_template_id": self.product_tmpl_id.id,
            "default_product_product_id": self.id,
        }
        return accion
