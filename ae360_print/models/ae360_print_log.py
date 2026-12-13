# -*- coding: utf-8 -*-

import logging

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)


class AE360PrintLog(models.Model):
    _name = "ae360.print.log"
    _description = "Log de conexiones del Print Client"
    _order = "create_date desc"
    _rec_name = "message"

    client_id = fields.Many2one("ae360.print.client", string="Cliente")
    hostname = fields.Char(string="Hostname", related="client_id.hostname", store=True)
    user_id = fields.Many2one("res.users", string="Usuario", related="client_id.user_id", store=True)
    event_type = fields.Selection([
        ("register", "Registro"),
        ("heartbeat", "Heartbeat"),
        ("print_job", "Trabajo de impresión"),
        ("job_status", "Estado de trabajo"),
        ("printer_update", "Actualización de impresoras"),
        ("error", "Error"),
        ("disconnect", "Desconexión"),
        ("reconnect", "Reconexión"),
        ("other", "Otro"),
    ], string="Tipo de evento", required=True, default="other")
    message = fields.Text(string="Mensaje", required=True)
    ip_address = fields.Char(string="IP")
    state = fields.Selection([
        ("success", "Éxito"),
        ("warning", "Advertencia"),
        ("error", "Error"),
        ("info", "Informativo"),
    ], string="Estado", default="info")
    request_data = fields.Text(string="Datos de la petición")
    response_data = fields.Text(string="Datos de la respuesta")

    @api.model
    def log_event(self, client_id, event_type, message, state="info", ip_address=None, request_data=None, response_data=None):
        """Registra un evento de conexión."""
        self.create({
            "client_id": client_id,
            "event_type": event_type,
            "message": message,
            "state": state,
            "ip_address": ip_address,
            "request_data": str(request_data)[:1000] if request_data else None,
            "response_data": str(response_data)[:1000] if response_data else None,
        })
        _logger.info(f"[PrintLog] {event_type}: {message}")

    def action_clean_old_logs(self, days=30):
        """Elimina logs más antiguos que X días."""
        cutoff = fields.Datetime.now() - fields.Datetime.to_timedelta(days)
        logs = self.search([("create_date", "<", cutoff)])
        count = len(logs)
        if count:
            logs.unlink()
        return count

    def action_clean_all_logs(self):
        """Elimina todos los logs."""
        count = len(self)
        if count:
            self.unlink()
        return count

    def action_clean_logs_wizard(self):
        """Abre el wizard de limpieza."""
        return {
            "type": "ir.actions.act_window",
            "name": "Limpiar logs",
            "res_model": "ae360.print.log.wizard",
            "view_mode": "form",
            "target": "new",
        }


class AE360PrintLogWizard(models.TransientModel):
    _name = "ae360.print.log.wizard"
    _description = "Wizard para limpiar logs"

    action = fields.Selection([
        ("clean_all", "Eliminar todos los logs"),
        ("clean_old", "Eliminar logs antiguos"),
    ], string="Acción", default="clean_old", required=True)
    days = fields.Integer(string="Días de antigüedad", default=30)

    def action_confirm(self):
        if self.action == "clean_all":
            count = self.env["ae360.print.log"].search([]).action_clean_all_logs()
        else:
            count = self.env["ae360.print.log"].action_clean_old_logs(days=self.days)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Limpieza completada",
                "message": f"Se eliminaron {count} registros de log.",
                "type": "success",
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
