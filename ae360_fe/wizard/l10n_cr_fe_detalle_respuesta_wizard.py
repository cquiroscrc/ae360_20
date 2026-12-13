# -*- coding: utf-8 -*-
"""Asistente modal: detalle completo de la respuesta de Hacienda en facturas."""

from markupsafe import escape

from odoo import api, fields, models


class L10nCrFeDetalleRespuestaWizard(models.TransientModel):
    _name = "l10n.cr.fe.detalle.respuesta.wizard"
    _description = "Detalle respuesta FE Hacienda"

    move_id = fields.Many2one(
        "account.move",
        string="Factura",
        required=True,
        readonly=True,
        ondelete="cascade",
    )
    interpretacion_html = fields.Html(
        string="Interpretación",
        compute="_compute_contenido",
        sanitize=False,
        readonly=True,
    )
    xml_respuesta_legible = fields.Text(
        string="XML de respuesta",
        compute="_compute_contenido",
        readonly=True,
    )
    tiene_xml = fields.Boolean(compute="_compute_contenido")

    @api.depends("move_id", "move_id.l10n_cr_fe_xml_respuesta", "move_id.l10n_cr_fe_estado")
    def _compute_contenido(self):
        for wizard in self:
            movimiento = wizard.move_id
            if not movimiento:
                wizard.interpretacion_html = ""
                wizard.xml_respuesta_legible = ""
                wizard.tiene_xml = False
                continue
            datos = movimiento.l10n_cr_fe_datos_respuesta_hacienda_panel()
            filas = datos.get("filas") or []
            if filas:
                filas_html = "".join(
                    "<tr>"
                    f'<th scope="row">{escape(str(fila.get("campo") or ""))}</th>'
                    f'<td>{escape(str(fila.get("valor") or "")).replace(chr(10), "<br/>")}</td>'
                    "</tr>"
                    for fila in filas
                )
                wizard.interpretacion_html = (
                    '<table class="table table-sm table-striped o_fe_respuesta_hacienda_grid">'
                    f"<tbody>{filas_html}</tbody></table>"
                )
            else:
                resumen = (movimiento.l10n_cr_fe_mensaje_resumen or "").strip()
                wizard.interpretacion_html = (
                    f"<p>{escape(resumen)}</p>" if resumen else '<p class="text-muted">—</p>'
                )
            texto_xml = (
                datos.get("texto_respuesta_formateado")
                or datos.get("texto_respuesta")
                or ""
            ).strip()
            wizard.xml_respuesta_legible = texto_xml
            wizard.tiene_xml = bool(texto_xml)
