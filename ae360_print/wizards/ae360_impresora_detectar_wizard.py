# -*- coding: utf-8 -*-

from odoo import api, fields, models


class AE360ImpresoraDetectarWizardAdd(models.TransientModel):
    _name = "ae360.impresora.detectar.wizard.add"
    _description = "Wizard para agregar impresoras detectadas"

    impresoras = fields.Text(
        string="Impresoras encontradas",
        readonly=True,
    )
    impresoras_ids = fields.Many2many(
        "ae360.impresora",
        string="Impresoras a agregar",
    )
    cantidad = fields.Integer(
        string="Cantidad",
        readonly=True,
    )

    def _default_cantidad(self):
        return len(self.env.context.get("impresoras_encontradas", []))

    def _default_impresoras(self):
        from json import dumps
        imp = self.env.context.get("impresoras_encontradas", [])
        return dumps(imp, indent=2)

    @api.model
    def default_get(self, fields_list):
        valores = super().default_get(fields_list)
        imp = self.env.context.get("impresoras_encontradas", [])
        valores["impresoras"] = self._default_impresoras()
        valores["cantidad"] = len(imp)
        return valores

    def action_agregar_impresoras(self):
        imp_data = self.env.context.get("impresoras_encontradas", [])
        company = self.env.company

        creadas = []
        for datos in imp_data:
            existente = self.env["ae360.impresora"].search([
                ("ip", "=", datos["ip"]),
                ("company_id", "=", company.id),
            ])
            if existente:
                continue

            nuevas = self.env["ae360.impresora"].create({
                "name": datos["nombre"],
                "company_id": company.id,
                "ip": datos["ip"],
                "puerto": datos.get("puerto", 9100),
                "proposito": "facturas",
                "tipo": "escpos_red",
                "metodo_conexion": "tcp_raw",
            })
            creadas.append(nuevas)

        return {
            "type": "ir.actions.act_view_reload",
        }