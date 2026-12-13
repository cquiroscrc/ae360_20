
# -*- coding: utf-8 -*-
"""Asistente: descarga o importación de catálogos externos FE (Hacienda / BCCR)."""

import base64
from odoo import _, fields, models
from odoo.exceptions import UserError


class Ae360FeInicializacionCatalogosWizard(models.TransientModel):
    _name = "ae360.fe.inicializacion.catalogos.wizard"
    _description = "Inicializar catálogos FE (Hacienda / importación)"

    texto_diagnostico = fields.Text(string="Diagnóstico", readonly=True)
    diagnostico_html = fields.Html(
        string="Estado de catálogos",
        readonly=True,
        sanitize=False,
    )
    archivo_cabys = fields.Binary(string="Archivo CABYS (XLSX)")
    nombre_archivo_cabys = fields.Char(string="Nombre archivo CABYS")
    archivo_ubicacion = fields.Binary(string="Archivo ubicaciones CR (XLSX)")
    nombre_archivo_ubicacion = fields.Char(string="Nombre archivo ubicaciones")
    archivo_forma_farmaceutica = fields.Binary(string="Archivo formas farmacéuticas (XLSX)")
    nombre_archivo_forma_farmaceutica = fields.Char(string="Nombre archivo formas")

    def default_get(self, campos):
        valores = super().default_get(campos)
        estado = self.env["ae360.fe.catalogos.estado"]
        if "texto_diagnostico" in campos:
            valores["texto_diagnostico"] = estado.obtener_texto_diagnostico_catalogos()
        if "diagnostico_html" in campos:
            valores["diagnostico_html"] = estado.obtener_diagnostico_html()
        return valores

    def _recargar_formulario(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "context": self.env.context,
        }

    def _recargar_sesion_interfaz(self):
        return {"type": "ir.actions.client", "tag": "reload_context"}

    def action_actualizar_diagnostico(self):
        self.ensure_one()
        estado = self.env["ae360.fe.catalogos.estado"]
        self.texto_diagnostico = estado.obtener_texto_diagnostico_catalogos()
        self.diagnostico_html = estado.obtener_diagnostico_html()
        return self._recargar_formulario()

    def action_descargar_xsd_v44(self):
        self.ensure_one()
        try:
            accion = self.env["ae360.fe.hacienda.sync"].sudo().sincronizar_esquemas_xsd_v44()
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("No se pudieron descargar los XSD: %s") % str(exc)) from exc
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_descargar_cabys(self):
        self.ensure_one()
        try:
            accion = self.env["l10n_cr.cabys.catalog"].sudo().action_sync_from_source()
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("CABYS: %s") % str(exc)) from exc
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_importar_cabys_desde_archivo(self):
        self.ensure_one()
        if not self.archivo_cabys:
            raise UserError(_("Seleccione un archivo XLSX de CABYS."))
        datos = base64.b64decode(self.archivo_cabys)
        try:
            accion = self.env["l10n_cr.cabys.catalog"].sudo().importar_cabys_desde_bytes(
                datos, self.nombre_archivo_cabys or _("importación manual")
            )
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("Importación CABYS: %s") % str(exc)) from exc
        self.archivo_cabys = False
        self.nombre_archivo_cabys = False
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_descargar_ubicaciones_cr(self):
        self.ensure_one()
        try:
            accion = self.env["l10n_cr.ubicacion.barrio"].sudo().action_sincronizar_ubicaciones_cr()
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("Ubicaciones: %s") % str(exc)) from exc
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_importar_ubicaciones_desde_archivo(self):
        self.ensure_one()
        if not self.archivo_ubicacion:
            raise UserError(_("Seleccione el XLSX de codificación territorial (Hacienda)."))
        datos = base64.b64decode(self.archivo_ubicacion)
        try:
            accion = self.env["l10n_cr.ubicacion.barrio"].sudo().importar_ubicaciones_cr_desde_bytes_xlsx(
                datos, self.nombre_archivo_ubicacion or _("importación manual")
            )
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("Importación ubicaciones: %s") % str(exc)) from exc
        self.archivo_ubicacion = False
        self.nombre_archivo_ubicacion = False
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_descargar_formas_farmaceuticas(self):
        self.ensure_one()
        try:
            accion = self.env["ae360.fe.hacienda.sync"].sudo().sincronizar_formas_farmaceuticas_hacienda()
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("Formas farmacéuticas: %s") % str(exc)) from exc
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_importar_formas_desde_archivo(self):
        self.ensure_one()
        if not self.archivo_forma_farmaceutica:
            raise UserError(_("Seleccione el Excel de formas farmacéuticas (Nota 9)."))
        datos = base64.b64decode(self.archivo_forma_farmaceutica)
        try:
            accion = self.env["l10n_cr.forma.farmaceutica"].sudo().importar_formas_farmaceuticas_desde_bytes_xlsx(
                datos, self.nombre_archivo_forma_farmaceutica or _("importación manual")
            )
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("Importación formas: %s") % str(exc)) from exc
        self.archivo_forma_farmaceutica = False
        self.nombre_archivo_forma_farmaceutica = False
        if accion and accion.get("type"):
            return accion
        return self.action_actualizar_diagnostico()

    def action_marcar_revision_inicial_completada(self):
        self.ensure_one()
        self.env["ae360.fe.catalogos.estado"].marcar_revision_inicial_completada()
        return self._recargar_sesion_interfaz()

    def action_todo_desde_hacienda(self):
        """Descarga XSD v4.4, CABYS, ubicaciones CR y formas farmacéuticas en secuencia."""
        self.ensure_one()
        try:
            self.env["ae360.fe.hacienda.sync"].sincronizar_esquemas_xsd_v44()
            self.env["l10n_cr.cabys.catalog"].action_sync_from_source()
            self.env["l10n_cr.ubicacion.barrio"].action_sincronizar_ubicaciones_cr()
            self.env["l10n_cr.forma.farmaceutica"].action_sincronizar_desde_hacienda()
        except UserError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise UserError(_("Error en descarga masiva: %s") % str(exc)) from exc
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Inicialización catálogos FE"),
                "message": _("Descargas desde Hacienda/BCCR ejecutadas. Revise el diagnóstico y recargue si hace falta."),
                "type": "success",
                "sticky": False,
            },
        }
