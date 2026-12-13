# -*- coding: utf-8 -*-
"""Sincronización de XSD v4.4 y catálogo forma farmacéutica (Nota 9) desde Hacienda."""

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class Ae360FeHaciendaSync(models.AbstractModel):
    _name = "ae360.fe.hacienda.sync"
    _description = "Sincronización catálogos y esquemas Hacienda CR"

    def _puede_sincronizar_fuentes_hacienda(self):
        usuario = self.env.user
        return usuario.has_group("base.group_system") or usuario.has_group(
            "account.group_account_manager"
        )

    def _notificacion_exito(self, titulo: str, mensaje: str):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": titulo,
                "message": mensaje,
                "type": "success",
                "sticky": False,
            },
        }

    @api.model
    def sincronizar_esquemas_xsd_v44(self):
        if not self._puede_sincronizar_fuentes_hacienda():
            raise AccessError(_("Solo administradores o responsables de contabilidad pueden sincronizar los XSD."))
        try:
            from odoo.addons.ae360_fe.cr_fe_services.xsd.xsd_sync import sincronizar_todos_los_esquemas_v44

            resultado = sincronizar_todos_los_esquemas_v44()
        except Exception as exc:  # noqa: BLE001
            raise UserError(
                _("No se pudieron descargar los esquemas XSD.\n\n%s") % str(exc)
            ) from exc
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ae360_fe.xsd_v44_ultima_sincronizacion", fields.Datetime.now().isoformat())
        n = len(resultado)
        return self._notificacion_exito(
            _("Esquemas XSD"),
            _("%s archivos descargados (incl. xmldsig). Reinicie workers si aplica.") % n,
        )

    @api.model
    def sincronizar_formas_farmaceuticas_hacienda(self):
        if not self._puede_sincronizar_fuentes_hacienda():
            raise AccessError(_("Solo administradores o responsables de contabilidad pueden sincronizar este catálogo."))
        return self.env["l10n_cr.forma.farmaceutica"].sudo().action_sincronizar_desde_hacienda()

    @api.model
    def sincronizar_correspondencia_ciiu_hacienda(self):
        if not self._puede_sincronizar_fuentes_hacienda():
            raise AccessError(
                _("Solo administradores o responsables de contabilidad pueden sincronizar CIIU.")
            )
        return self.env["l10n_cr.ciiu.correspondencia"].sudo().action_sincronizar_desde_hacienda()
